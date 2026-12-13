"""Integration tests against the repository's disposable UAMP 1.0 service."""
from __future__ import annotations

import hashlib
import ipaddress
import os
import secrets
import socket
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlunsplit

SDK = Path(__file__).resolve().parents[1]
SERVER = SDK.parents[1] / "reference_shell" / "uamp_reference_server.py"
sys.path.insert(0, str(SDK))

from uamp_client import (  # noqa: E402
    AsyncUampClient,
    IngestRequest,
    RecallItem,
    RecallRequest,
    UampClient,
    VerifyRequest,
)

SCOPE = "org:acme/dept:ops"
TEXT = "Quartz 海🌊"
DIGEST = hashlib.sha256(TEXT.encode()).hexdigest()


class ReferenceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        host = socket.gethostbyname("localhost")
        self.assertTrue(ipaddress.ip_address(host).is_loopback)
        local = patch.dict(os.environ, {"no_proxy": host, "NO_PROXY": host})
        local.start()
        self.addCleanup(local.stop)
        self.token = secrets.token_urlsafe(24)
        server = subprocess.Popen(
            [sys.executable, "-B", str(SERVER), "--port", "0"],
            env=dict(os.environ, UAMP_TOKEN=self.token, UAMP_PEER_TOKEN=""),
            stdout=subprocess.PIPE,
        )

        def stop() -> None:
            server.kill()
            server.wait()
            server.stdout.close()

        self.addCleanup(stop)
        timer = threading.Timer(10, server.kill)
        timer.start()
        try:
            port = int(server.stdout.readline())
        finally:
            timer.cancel()
            timer.join()
        self.origin = urlunsplit(("http", f"{host}:{port}", "", "", ""))

    def test_sync_nonempty_recall_and_verify(self) -> None:
        client = UampClient(self.origin, token=self.token)
        receipt = client.ingest(IngestRequest(write_scope=SCOPE, raw_payload=TEXT))
        self.assertEqual(receipt.payload_sha256, DIGEST)
        result = client.recall(RecallRequest(query="Quartz", read_scopes=[SCOPE]))
        self.assertEqual(len(result.items), 1)
        hit = result.items[0]
        self.assertEqual(hit.event_id, receipt.event_id)
        self.assertEqual(hit.source_scope, SCOPE)
        self.assertEqual(hit.excerpt, TEXT)
        self.assertEqual(hit.utf8_byte_span, (0, len(TEXT.encode())))
        self.assertEqual(hit.sha256_digest, DIGEST)
        self.assertIsNone(hit.classification)
        proof = client.verify(VerifyRequest(hit.event_id, hit.sha256_digest, hit.utf8_byte_span))
        self.assertTrue(proof.verified)
        self.assertEqual(proof.raw_span_text, TEXT)
        self.assertEqual(proof.recomputed_sha256, DIGEST)
        self.assertEqual(proof.scope_uri, SCOPE)
        self.assertFalse(client.verify(VerifyRequest(hit.event_id, "0" * 64)).verified)
        self.assertIsNone(client.health().embedded_models)

    async def test_async_nonempty_recall_and_verify_span(self) -> None:
        client = AsyncUampClient(self.origin, token=self.token)
        receipt = await client.ingest(IngestRequest(write_scope=SCOPE, raw_payload=TEXT))
        result = await client.recall(RecallRequest(query="Quartz", read_scopes=[SCOPE]))
        self.assertEqual(len(result.items), 1)
        hit = result.items[0]
        self.assertEqual(hit.event_id, receipt.event_id)
        self.assertIsNone(hit.classification)
        start = TEXT.encode().index("海".encode())
        digest = hashlib.sha256("海".encode()).hexdigest()
        proof = await client.verify(VerifyRequest(hit.event_id, digest, (start, start + 3)))
        self.assertTrue(proof.verified)
        self.assertEqual(proof.raw_span_text, "海")
        self.assertEqual(proof.recomputed_sha256, digest)


class RecallItemTest(unittest.TestCase):
    def test_optional_fields_and_required_evidence(self) -> None:
        item = dict(event_id="event", source_scope=SCOPE, version_state="active",
                    effective_at="2026-01-01T00:00:00Z", utf8_byte_span=[0, len(TEXT.encode())],
                    excerpt=TEXT, sha256_digest=DIGEST)
        parsed = RecallItem.from_dict(item)
        self.assertIsNone(parsed.classification)
        self.assertIsNone(parsed.superseded_by)
        self.assertIsNone(RecallItem.from_dict(dict(item, classification=None)).classification)
        legacy = RecallItem.from_dict(dict(item, classification="restricted", superseded_by="next"))
        self.assertEqual((legacy.classification, legacy.superseded_by), ("restricted", "next"))
        del item["sha256_digest"]
        with self.assertRaises(KeyError):
            RecallItem.from_dict(item)
