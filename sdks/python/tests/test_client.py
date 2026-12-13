from __future__ import annotations

import hashlib
import json
import secrets
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from uamp_client import (  # noqa: E402
    AsyncUampClient,
    BoundedRetryQueue,
    IngestRequest,
    RecallRequest,
    UampClient,
    UampError,
    VerifyRequest,
)


class MockState:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(24)
        self.fail_ingest = False
        self.events: Dict[str, Dict[str, Any]] = {}
        self.idempotency: Dict[str, Dict[str, Any]] = {}
        self.requests: List[Dict[str, Any]] = []


def make_handler(state: MockState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, obj: Dict[str, Any], content_type: str = "application/json") -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            state.requests.append({"method": "GET", "path": self.path, "headers": hdrs})
            if self.path == "/v2/health":
                self._send_json(
                    200,
                    {
                        "status": "healthy",
                        "service": "uamp-server",
                        "version": "2.1.0",
                        "embedded_models": False,
                        "license_state": "active",
                    },
                )
            elif self.path == "/v2/memories/scopes":
                if hdrs.get("authorization") != f"Bearer {state.token}":
                    self._send_json(
                        401,
                        {
                            "type": "about:blank",
                            "title": "Unauthorized",
                            "status": 401,
                            "detail": "invalid token",
                            "error_code": "AUTH_INVALID_TOKEN",
                        },
                        "application/problem+json",
                    )
                    return
                self._send_json(
                    200,
                    {
                        "actor_id": "py-sdk-user",
                        "read_scopes": ["org:acme/dept:eng"],
                        "write_scopes": ["org:acme/dept:eng"],
                        "max_classification": "confidential",
                    },
                )
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw_body.decode("utf-8"))
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            state.requests.append(
                {"method": "POST", "path": self.path, "headers": hdrs, "body": payload}
            )

            if hdrs.get("authorization") != f"Bearer {state.token}":
                self._send_json(
                    401,
                    {
                        "type": "about:blank",
                        "title": "Unauthorized",
                        "status": 401,
                        "detail": "missing bearer token",
                        "error_code": "AUTH_INVALID_TOKEN",
                    },
                    "application/problem+json",
                )
                return

            if self.path == "/v2/memories/ingest":
                if state.fail_ingest:
                    self._send_json(
                        503,
                        {
                            "type": "about:blank",
                            "title": "Service Unavailable",
                            "status": 503,
                            "detail": "temporary maintenance",
                            "error_code": "RATE_LIMIT_EXCEEDED",
                        },
                        "application/problem+json",
                    )
                    return
                if payload.get("write_scope") == "org:denied":
                    self._send_json(
                        403,
                        {
                            "type": "about:blank",
                            "title": "Forbidden",
                            "status": 403,
                            "detail": "write scope forbidden",
                            "error_code": "AUTH_SCOPE_FORBIDDEN",
                        },
                        "application/problem+json",
                    )
                    return
                idem = hdrs.get("idempotency-key", "")
                if idem in state.idempotency:
                    prev = dict(state.idempotency[idem])
                    prev["idempotency_replayed"] = True
                    self._send_json(200, prev)
                    return
                seq = len(state.events) + 1
                ev_id = f"ev_{seq}"
                text = str(payload["raw_payload"])
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                receipt = {
                    "event_id": ev_id,
                    "logical_seq": seq,
                    "write_scope": payload["write_scope"],
                    "payload_sha256": digest,
                    "utf8_byte_len": len(text.encode("utf-8")),
                    "committed_at": "2026-11-28T00:00:00Z",
                    "idempotency_replayed": False,
                }
                state.events[ev_id] = {
                    "scope": payload["write_scope"],
                    "text": text,
                    "sha256": digest,
                }
                if idem:
                    state.idempotency[idem] = receipt
                self._send_json(201, receipt)
            elif self.path == "/v2/memories/recall":
                items = []
                q = str(payload.get("query", "")).lower()
                for ev_id, ev in state.events.items():
                    if q in ev["text"].lower():
                        items.append(
                            {
                                "event_id": ev_id,
                                "source_scope": ev["scope"],
                                "classification": "internal",
                                "version_state": "active",
                                "superseded_by": None,
                                "effective_at": "2026-11-28T00:00:00Z",
                                "utf8_byte_span": [0, len(ev["text"].encode("utf-8"))],
                                "excerpt": ev["text"],
                                "sha256_digest": ev["sha256"],
                            }
                        )
                self._send_json(
                    200,
                    {
                        "items": items,
                        "server_logical_seq": len(state.events),
                        "recall_latency_ms": 1.1,
                    },
                )
            elif self.path == "/v2/memories/verify":
                ev_id = payload["event_id"]
                ev = state.events.get(ev_id)
                if ev is None:
                    self._send_json(
                        404,
                        {
                            "type": "about:blank",
                            "title": "Not Found",
                            "status": 404,
                            "detail": "missing event",
                            "error_code": "AUDIT_SHA256_MISMATCH",
                        },
                        "application/problem+json",
                    )
                    return
                verified = ev["sha256"] == payload["expected_sha256"]
                self._send_json(
                    200,
                    {
                        "verified": verified,
                        "recomputed_sha256": ev["sha256"],
                        "raw_span_text": ev["text"],
                        "scope_uri": ev["scope"],
                    },
                )
            else:
                self._send_json(404, {"error": "not found"})

    return Handler


class UampClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.state = MockState()
        self.server = ThreadingHTTPServer(("localhost", 0), make_handler(self.state))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = urlunsplit(("http", f"{host}:{port}", "", "", ""))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_sync_crud_and_headers(self) -> None:
        client = UampClient(
            self.base_url,
            token=self.state.token,
            runtime="lmos-proxy",
            consistency="strong",
        )
        health = client.health()
        self.assertEqual(health.status, "healthy")
        self.assertIs(health.embedded_models, False)

        scopes = client.list_scopes()
        self.assertEqual(scopes.actor_id, "py-sdk-user")
        self.assertEqual(scopes.write_scopes, ["org:acme/dept:eng"])

        receipt = client.ingest(
            IngestRequest(
                write_scope="org:acme/dept:eng",
                raw_payload="Deploy window is Friday.",
                classification="internal",
            )
        )
        self.assertEqual(receipt.event_id, "ev_1")
        self.assertFalse(receipt.idempotency_replayed)

        ingest_call = [r for r in self.state.requests if r["path"] == "/v2/memories/ingest"][0]
        self.assertEqual(ingest_call["headers"]["x-lmos-consistency"], "strong")
        self.assertEqual(ingest_call["headers"]["x-lmos-runtime"], "lmos-proxy")
        self.assertEqual(len(ingest_call["headers"]["idempotency-key"]), 64)

        recalled = client.recall(
            RecallRequest(
                query="Friday",
                read_scopes=["org:acme/dept:eng"],
                top_k=5,
            )
        )
        self.assertEqual(len(recalled.items), 1)
        self.assertEqual(recalled.items[0].classification, "internal")
        self.assertEqual(recalled.items[0].excerpt, "Deploy window is Friday.")

        verified = client.verify(
            VerifyRequest(
                event_id=receipt.event_id,
                expected_sha256=receipt.payload_sha256,
            )
        )
        self.assertTrue(verified.verified)
        self.assertEqual(verified.raw_span_text, "Deploy window is Friday.")

    def test_problem_details_error_and_retry_queue_with_backoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spool_file = Path(tmpdir) / "py_spool.jsonl"
            queue = BoundedRetryQueue(max_size=3, base_delay_s=0.01, spool_path=spool_file)
            client = UampClient(
                self.base_url,
                token=self.state.token,
                retry_queue=queue,
            )

            with self.assertRaises(UampError) as ctx:
                client.ingest(
                    IngestRequest(write_scope="org:denied", raw_payload="forbidden")
                )
            self.assertEqual(ctx.exception.status, 403)
            self.assertEqual(ctx.exception.error_code, "AUTH_SCOPE_FORBIDDEN")
            self.assertFalse(ctx.exception.queued)
            self.assertEqual(len(queue), 0)

            self.state.fail_ingest = True
            with self.assertRaises(UampError) as transient_ctx:
                client.ingest(
                    IngestRequest(write_scope="org:acme/dept:eng", raw_payload="queued item"),
                    idempotency_key="fixed-key-1",
                )
            self.assertTrue(transient_ctx.exception.transient)
            self.assertTrue(transient_ctx.exception.queued)
            self.assertEqual(len(queue), 1)
            self.assertTrue(spool_file.exists())

            # Recover server and flush retry queue.
            self.state.fail_ingest = False
            report = client.flush_retry_queue(force=True)
            self.assertEqual(report.succeeded, 1)
            self.assertEqual(report.remaining, 0)

            # Verify ring buffer eviction respects max_size=3.
            for idx in range(5):
                queue.enqueue(f"k-{idx}", {"write_scope": "org:acme", "raw_payload": str(idx)})
            self.assertEqual(len(queue), 3)
            self.assertEqual([it.idempotency_key for it in queue.items()], ["k-2", "k-3", "k-4"])


class AsyncUampClientTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.state = MockState()
        self.server = ThreadingHTTPServer(("localhost", 0), make_handler(self.state))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = urlunsplit(("http", f"{host}:{port}", "", "", ""))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    async def test_async_ingest_recall_and_flush(self) -> None:
        queue = BoundedRetryQueue(max_size=10, base_delay_s=0.01)
        client = AsyncUampClient(
            self.base_url,
            token=self.state.token,
            runtime="custom",
            retry_queue=queue,
        )
        scopes = await client.list_scopes()
        self.assertEqual(scopes.max_classification, "confidential")

        self.state.fail_ingest = True
        with self.assertRaises(UampError):
            await client.ingest(
                IngestRequest(write_scope="org:acme/dept:eng", raw_payload="Async memory"),
                idempotency_key="async-k-1",
            )
        self.assertEqual(len(queue), 1)

        self.state.fail_ingest = False
        report = await client.flush_retry_queue(force=True)
        self.assertEqual(report.succeeded, 1)
        recalled = await client.recall(
            RecallRequest(query="Async", read_scopes=["org:acme/dept:eng"])
        )
        self.assertEqual(len(recalled.items), 1)
        self.assertEqual(recalled.items[0].excerpt, "Async memory")


if __name__ == "__main__":
    unittest.main()
