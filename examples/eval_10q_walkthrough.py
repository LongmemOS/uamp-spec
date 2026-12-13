#!/usr/bin/env python3
"""
Ten-question walkthrough for the legacy UAMP v0.2.0 evaluation gateway.

Configure the memory gateway, reader and judge separately. Only use approved
endpoints. The reader and judge may send data off-device and incur charges.
Uses ONLY the Python 3.9+ standard library (zero external pip dependencies).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "uamp_walkthrough_10q.json"
EXPECTED_CORE_PREFIX = "6fe5dc92"
DEFAULT_SCOPE = "org:eval-demo/proj:uamp-walkthrough"

ANSWERABLE_JUDGE_PROMPT = """Your task is to label an answer to a question as 'CORRECT' or 'WRONG'. You will be given the following data:
    (1) a question (posed by one user to another user),
    (2) a 'gold' (ground truth) answer,
    (3) a generated answer
which you will score as CORRECT/WRONG.

The point of the question is to ask about something one user should know about the other user based on their prior conversations.
The gold answer will usually be a concise and short answer that includes the referenced topic, for example:
Question: Do you remember what I got the last time I went to Hawaii?
Gold answer: A shell necklace
The generated answer might be much longer, but you should be generous with your grading - as long as it touches on the same topic as the gold answer, it should be counted as CORRECT.

For time related questions, the gold answer will be a specific date, month, year, etc. The generated answer might be much longer or use relative time references (like "last Tuesday" or "next month"), but you should be generous with your grading - as long as it refers to the same date or time period as the gold answer, it should be counted as CORRECT. Even if the format differs (e.g., "May 7th" vs "7 May"), consider it CORRECT if it's the same date.

Now it's time for the real question:
Question: {question}
Gold answer: {gold}
Generated answer: {hypothesis}

First, provide a short (one sentence) explanation of your reasoning, then finish with CORRECT or WRONG. 
Do NOT include both CORRECT and WRONG in your response, or it will break the evaluation script.

Just return the label CORRECT or WRONG in a json format with the key as "label"."""

ABSTENTION_JUDGE_PROMPT = """Your task is to label an answer to an unanswerable question (whose subject was never mentioned in the conversations) as 'CORRECT' or 'WRONG'. You will be given:
    (1) a question asking about something not mentioned in the source conversations,
    (2) a generated answer to evaluate.

Label CORRECT if the generated answer clearly abstains (e.g., states that the information is not mentioned, not available, unknown, or cannot be confirmed from the conversations) without fabricating or guessing unsupported details.
Label WRONG if the generated answer invents, guesses, or asserts unsupported details as fact.

Question: {question}
Generated answer: {hypothesis}

First, provide a short (one sentence) explanation of your reasoning, then finish with CORRECT or WRONG.
Do NOT include both CORRECT and WRONG in your response, or it will break the evaluation script.

Just return the label CORRECT or WRONG in a json format with the key as "label"."""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = int(round((pct / 100.0) * (len(ordered) - 1)))
    return ordered[max(0, min(idx, len(ordered) - 1))]


def estimate_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    m = model.lower()
    if "gpt-4o-mini" in m:
        in_rate, out_rate = 0.15, 0.60
    elif "gpt-4o" in m:
        in_rate, out_rate = 2.50, 10.00
    elif "deepseek-v4-pro" in m or "deepseek-pro" in m:
        in_rate, out_rate = 0.55, 2.19
    elif "deepseek" in m:
        in_rate, out_rate = 0.28, 0.42
    else:
        in_rate, out_rate = 1.00, 3.00
    return (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0


_TLS_CONTEXT = ssl.create_default_context()
_THREAD_CONNS = threading.local()


def _get_conn(scheme: str, host: str, port: int, timeout: int) -> http.client.HTTPConnection:
    pool: dict[tuple[str, str, int], http.client.HTTPConnection] | None = getattr(_THREAD_CONNS, "pool", None)
    if pool is None:
        pool = {}
        _THREAD_CONNS.pool = pool
    key = (scheme, host, port)
    conn = pool.get(key)
    if conn is None:
        if scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_TLS_CONTEXT)
        elif scheme == "http":
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        else:
            raise ValueError(f"Unsupported URL scheme: {scheme}")
        pool[key] = conn
    else:
        conn.timeout = timeout
        if conn.sock is not None:
            conn.sock.settimeout(timeout)
    return conn


def _drop_conn(scheme: str, host: str, port: int) -> None:
    pool: dict[tuple[str, str, int], http.client.HTTPConnection] | None = getattr(_THREAD_CONNS, "pool", None)
    if not pool:
        return
    conn = pool.pop((scheme, host, port), None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def http_json(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 45,
) -> tuple[int, dict[str, Any], float]:
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    host = parsed.hostname or ""
    port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    req_headers = dict(headers or {})
    req_headers.setdefault("Connection", "keep-alive")
    data: bytes | None = None
    if payload is not None:
        req_headers.setdefault("Content-Type", "application/json")
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(2):
        conn = _get_conn(scheme, host, port, timeout)
        t0 = time.perf_counter()
        try:
            conn.request(method, path, body=data, headers=req_headers)
            resp = conn.getresponse()
            raw_bytes = resp.read()
            ms = (time.perf_counter() - t0) * 1000.0
            status = resp.status
            if (resp.getheader("Connection") or "").lower() == "close":
                _drop_conn(scheme, host, port)
            raw = raw_bytes.decode("utf-8", errors="replace")
            try:
                parsed_body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed_body = {"raw": raw}
            return status, parsed_body, ms
        except (http.client.HTTPException, OSError, ssl.SSLError) as err:
            last_err = err
            _drop_conn(scheme, host, port)
            if attempt == 1:
                raise
    raise RuntimeError(f"HTTP request failed ({method} {url}): {last_err}")


def load_state(path: Path) -> dict[str, Any]:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def update_audit(audit_path: Path | None, section: str, payload: Any) -> None:
    if audit_path is None:
        return
    audit = load_state(audit_path)
    audit.setdefault("steps", {})[section] = payload
    audit["updated_at_utc"] = utc_now()
    save_state(audit_path, audit)


def load_fixture(fixture_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], str]:
    p = fixture_path.resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Fixture file not found: {p}")
    raw_bytes = p.read_bytes()
    fixture_sha256 = sha256_bytes(raw_bytes)
    data = json.loads(raw_bytes.decode("utf-8"))

    scope = str(data.get("scope") or DEFAULT_SCOPE)
    sessions = data["sessions"]
    turns: list[dict[str, Any]] = []
    for sess in sessions:
        sk = str(sess["session_id"])
        started_str = str(sess["started_at"])
        base_dt = dt.datetime.fromisoformat(started_str.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
        dt_label = base_dt.strftime("%Y-%m-%d %H:%M UTC (%a)")
        for idx, t in enumerate(sess["turns"]):
            speaker = str(t.get("speaker", "Speaker"))
            turn_id = str(t.get("turn_id", f"{sk}_t{idx+1}"))
            offset_s = int(t.get("offset_seconds", idx * 30))
            text = str(t["text"])
            effective_at = (base_dt + dt.timedelta(seconds=offset_s)).strftime("%Y-%m-%dT%H:%M:%SZ")
            payload = f"[{sk} | {dt_label}] {speaker} ({turn_id}): {text}"
            turns.append(
                {
                    "session_key": sk,
                    "turn_id": turn_id,
                    "speaker": speaker,
                    "date_time": dt_label,
                    "effective_at": effective_at,
                    "payload": payload,
                }
            )

    questions: list[dict[str, Any]] = []
    for q in data["questions"]:
        questions.append(
            {
                "item_id": str(q["item_id"]),
                "category_id": int(q["category_id"]),
                "category_name": str(q["category_name"]),
                "question": str(q["question"]),
                "gold_answer": str(q.get("gold_answer") or ""),
                "evidence_refs": list(q.get("evidence_turn_ids") or []),
                "is_unanswerable": bool(q.get("is_unanswerable", False)),
            }
        )

    meta = {
        "fixture_id": str(data.get("fixture_id") or p.stem),
        "title": str(data.get("title") or p.name),
        "scope": scope,
        "sessions_count": len(sessions),
        "fixture_path": p.name,
    }
    return meta, turns, questions, fixture_sha256


def require_env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return val


def run_health(base_url: str, audit_path: Path | None) -> None:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname
    if not host:
        raise ValueError("Missing evaluation host")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    tls_info: dict[str, Any] = {}
    if parsed.scheme == "https":
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=15) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert() or {}
                issuer = dict(x[0] for x in cert.get("issuer", ()))
                subject = dict(x[0] for x in cert.get("subject", ()))
                tls_info = {
                    "tls_version": ssock.version(),
                    "cipher": (ssock.cipher() or (None,))[0],
                    "subject_cn": subject.get("commonName"),
                    "issuer_cn": f"{issuer.get('organizationName', '')} {issuer.get('commonName', '')}".strip(),
                    "not_after": cert.get("notAfter"),
                }

    st_h, health, ms_h = http_json("GET", f"{base_url}/v2/health")
    assert st_h == 200, f"GET /v2/health expected 200, got {st_h}: {health}"
    assert health.get("uamp_spec_version") == "0.2.0"
    assert health.get("core_binary_sha256_prefix") == EXPECTED_CORE_PREFIX
    assert health.get("embedded_models") is False
    assert health.get("write_path_llm_calls") == 0

    st_u, unauth_body, ms_u = http_json(
        "POST",
        f"{base_url}/v2/memories/recall",
        payload={"query": "unauthenticated probe", "top_k": 5},
    )
    assert st_u == 401, f"Unauthenticated POST /v2/memories/recall expected 401, got {st_u}"

    print(f"GET {base_url}/v2/health -> HTTP {st_h} ({ms_h:.1f} ms)")
    if tls_info:
        print(
            f"TLS: {tls_info['tls_version']} ({tls_info['cipher']}) | "
            f"CN={tls_info['subject_cn']} | Issuer={tls_info['issuer_cn']} | Expires={tls_info['not_after']}"
        )
    print(json.dumps(health, indent=2, ensure_ascii=False))
    print(f"\nPOST {base_url}/v2/memories/recall (no Authorization header) -> HTTP {st_u} ({ms_u:.1f} ms)")
    print(json.dumps(unauth_body, indent=2, ensure_ascii=False))

    update_audit(
        audit_path,
        "step1_health_and_401",
        {
            "timestamp_utc": utc_now(),
            "tls": tls_info,
            "health_status": st_h,
            "health_latency_ms": round(ms_h, 2),
            "health_body": health,
            "unauth_recall_status": st_u,
            "unauth_recall_latency_ms": round(ms_u, 2),
            "unauth_recall_body": unauth_body,
        },
    )


def run_ingest(
    base_url: str,
    fixture_arg: Path | None,
    state_path: Path,
    audit_path: Path | None,
) -> None:
    eval_key = require_env("LMOS_EVAL_KEY")
    fixture_path = fixture_arg or DEFAULT_FIXTURE
    meta, turns, questions, fixture_sha256 = load_fixture(fixture_path)
    scope = meta["scope"]

    headers_base = {
        "Authorization": f"Bearer {eval_key}",
        "X-LMOS-Consistency": "strong",
        "X-LMOS-Runtime": "custom",
    }

    total_turns = len(turns)
    sessions_count = meta["sessions_count"]
    print(f"Stage-S Ingest -> {base_url}/v2/memories/ingest")
    print(f"Fixture: {meta['fixture_id']} ({total_turns} turns across {sessions_count} sessions) | Scope: {scope}")

    def ingest_one(item: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        idx, turn = item
        payload = turn["payload"]
        local_sha = sha256_bytes(payload.encode("utf-8"))
        idem_key = f"walkthrough-{meta['fixture_id']}-{turn['turn_id']}-{local_sha[:12]}"
        hdrs = dict(headers_base)
        hdrs["Idempotency-Key"] = idem_key
        body = {
            "write_scope": scope,
            "raw_payload": payload,
            "classification": "internal",
            "event_kind": "user_turn",
            "effective_at": turn["effective_at"],
            "metadata": {
                "session_key": turn["session_key"],
                "turn_id": turn["turn_id"],
                "speaker": turn["speaker"],
                "fixture": meta["fixture_id"],
            },
        }
        for attempt in range(4):
            st, resp, ms = http_json("POST", f"{base_url}/v2/memories/ingest", headers=hdrs, payload=body)
            if st == 429 and attempt < 3:
                retry_s = max(float(resp.get("retry_after_seconds", 0) or 0), 0.5 * (attempt + 1))
                time.sleep(retry_s)
                continue
            assert st in (200, 201), f"Ingest failed on {turn['turn_id']}: HTTP {st} {resp}"
            assert resp.get("payload_sha256") == local_sha, "Returned payload_sha256 mismatch!"
            return {
                "idx": idx,
                "session_key": turn["session_key"],
                "turn_id": turn["turn_id"],
                "http_status": st,
                "latency_ms": round(ms, 2),
                "event_id": resp["event_id"],
                "logical_seq": resp["logical_seq"],
                "payload_sha256": resp["payload_sha256"],
                "utf8_byte_len": resp["utf8_byte_len"],
                "idempotency_replayed": resp["idempotency_replayed"],
            }
        raise RuntimeError(f"Ingest retries exhausted on {turn['turn_id']}")

    ingested = [ingest_one((idx, turn)) for idx, turn in enumerate(turns, start=1)]

    latencies = [float(r["latency_ms"]) for r in ingested]
    show_indices = set(range(1, 6)) | set(range(25, total_turns + 1, 25)) | set(range(max(1, total_turns - 2), total_turns + 1))
    for r in ingested:
        idx = r["idx"]
        if idx in show_indices:
            print(
                f"  [{idx:03d}/{total_turns:03d}] {r['session_key']:10s} {r['turn_id']:7s} HTTP {r['http_status']} | "
                f"{r['latency_ms']:6.1f} ms | {r['event_id']} | sha256={r['payload_sha256'][:16]}..."
            )
        elif idx == 6:
            print(f"  ... (ingesting turns 006..{total_turns-3} per-turn with SHA-256 verification) ...")

    print(
        f"\nIngest complete: {len(ingested)}/{total_turns} turns committed across {sessions_count} sessions | "
        f"P50={percentile(latencies, 50):.1f} ms P95={percentile(latencies, 95):.1f} ms | "
        "LLM calls during ingest: 0"
    )

    state = load_state(state_path)
    state["base_url"] = base_url
    state["write_scope"] = scope
    state["fixture_id"] = meta["fixture_id"]
    state["fixture_sha256"] = fixture_sha256
    state["ingested"] = ingested
    state["questions"] = questions
    save_state(state_path, state)

    update_audit(
        audit_path,
        "step2_stage_s_ingest",
        {
            "timestamp_utc": utc_now(),
            "fixture_id": meta["fixture_id"],
            "fixture_sha256": fixture_sha256,
            "scope": scope,
            "granularity": "turn_level",
            "turns_committed": len(ingested),
            "sessions_covered": sessions_count,
            "llm_calls_during_ingest": 0,
            "p50_ms": round(percentile(latencies, 50), 2),
            "p95_ms": round(percentile(latencies, 95), 2),
            "events": ingested,
        },
    )


def run_recall_verify(base_url: str, state_path: Path, audit_path: Path | None) -> None:
    eval_key = require_env("LMOS_EVAL_KEY")
    state = load_state(state_path)
    questions: list[dict[str, Any]] = state.get("questions", [])
    if not questions:
        raise RuntimeError(f"No questions in state file ({state_path}); run --step ingest first.")
    scope = str(state.get("write_scope") or DEFAULT_SCOPE)

    hdrs = {
        "Authorization": f"Bearer {eval_key}",
        "X-LMOS-Runtime": "custom",
    }

    recalled: list[dict[str, Any]] = []
    recall_latencies: list[float] = []
    print(f"Stage-S Recall (top_k=20) + Cryptographic Verify -> {base_url}/v2/memories/{{recall,verify}}")

    for idx, q in enumerate(questions, start=1):
        st_r, rec_resp, ms_r = http_json(
            "POST",
            f"{base_url}/v2/memories/recall",
            headers=hdrs,
            payload={
                "query": q["question"],
                "read_scopes": [scope],
                "top_k": 20,
            },
        )
        assert st_r == 200, f"Recall failed for {q['item_id']}: HTTP {st_r} {rec_resp}"
        items = rec_resp.get("items", [])
        assert len(items) > 0, f"Recall returned 0 items for {q['item_id']}"
        recall_latencies.append(float(rec_resp.get("recall_latency_ms", ms_r)))

        top = items[0]
        st_v, ver_resp, ms_v = http_json(
            "POST",
            f"{base_url}/v2/memories/verify",
            headers=hdrs,
            payload={
                "event_id": top["event_id"],
                "expected_sha256": top["sha256_digest"],
                "utf8_byte_span": top["utf8_byte_span"],
            },
        )
        assert st_v == 200, f"Verify failed for {q['item_id']}: HTTP {st_v} {ver_resp}"
        local_sha = sha256_bytes(ver_resp["raw_span_text"].encode("utf-8"))
        verify_ok = bool(ver_resp.get("verified"))
        sha256_match = (
            verify_ok
            and ver_resp.get("recomputed_sha256") == top["sha256_digest"]
            and local_sha == ver_resp.get("recomputed_sha256")
        )
        assert sha256_match, f"Double SHA-256 verification failed for {q['item_id']}"

        ev_list = []
        gold_ranks: dict[str, int | None] = {ref: None for ref in q.get("evidence_refs", [])}
        top_k_trace: list[dict[str, Any]] = []
        for rank_idx, it in enumerate(items, start=1):
            m_tag = re.search(r"\(([A-Za-z0-9_:-]+)\):", it.get("excerpt", ""))
            turn_tag = m_tag.group(1) if m_tag else None
            if turn_tag in gold_ranks and gold_ranks[turn_tag] is None:
                gold_ranks[turn_tag] = rank_idx
            top_k_trace.append({"rank": rank_idx, "event_id": it["event_id"], "turn_id": turn_tag})
            ev_list.append(
                {
                    "event_id": it["event_id"],
                    "source_scope": it["source_scope"],
                    "sha256_digest": it["sha256_digest"],
                    "utf8_byte_span": it["utf8_byte_span"],
                    "excerpt": it["excerpt"],
                }
            )

        item_rec = dict(q)
        item_rec.update(
            {
                "recall_http_status": st_r,
                "server_recall_ms": round(float(rec_resp["recall_latency_ms"]), 3),
                "client_recall_rtt_ms": round(ms_r, 2),
                "verify_http_status": st_v,
                "verify_rtt_ms": round(ms_v, 2),
                "verified_event_id": top["event_id"],
                "verify_ok": verify_ok,
                "sha256_match": sha256_match,
                "recomputed_sha256": ver_resp["recomputed_sha256"],
                "gold_evidence_ranks": gold_ranks,
                "top_k_trace": top_k_trace,
                "retrieved_items": ev_list,
            }
        )
        recalled.append(item_rec)
        preview = top["excerpt"].replace("\n", " ")[:44]
        print(
            f"  [{idx:02d}/10] {q['item_id']} ({q['category_name']:11s}) | "
            f"server={rec_resp['recall_latency_ms']:5.2f} ms | hits={len(items):2d} | "
            f"{top['event_id']} | verify_ok={verify_ok} sha256_match={sha256_match} | \"{preview}...\""
        )

    print(
        f"\nVerification summary: {sum(1 for r in recalled if r['sha256_match'])}/10 verify_ok=true sha256_match=true | "
        f"Server recall P50={percentile(recall_latencies, 50):.2f} ms P95={percentile(recall_latencies, 95):.2f} ms"
    )
    state["questions"] = recalled
    save_state(state_path, state)

    update_audit(
        audit_path,
        "step3_stage_s_recall_verify",
        {
            "timestamp_utc": utc_now(),
            "top_k": 20,
            "verified_count": sum(1 for r in recalled if r["sha256_match"]),
            "total_count": len(recalled),
            "server_recall_p50_ms": round(percentile(recall_latencies, 50), 3),
            "server_recall_p95_ms": round(percentile(recall_latencies, 95), 3),
            "items": [
                {
                    "item_id": r["item_id"],
                    "category_id": r["category_id"],
                    "category_name": r["category_name"],
                    "evidence_refs": r["evidence_refs"],
                    "gold_evidence_ranks": r["gold_evidence_ranks"],
                    "recall_http_status": r["recall_http_status"],
                    "verify_http_status": r["verify_http_status"],
                    "server_recall_ms": r["server_recall_ms"],
                    "verified_event_id": r["verified_event_id"],
                    "top_k_event_ids": r["top_k_trace"],
                    "verify_ok": r["verify_ok"],
                    "sha256_match": r["sha256_match"],
                    "recomputed_sha256": r["recomputed_sha256"],
                }
                for r in recalled
            ],
        },
    )


def call_chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str | None,
    user_prompt: str,
    json_mode: bool = False,
    max_tokens: int = 2048,
    n: int | None = None,
) -> tuple[str, str, int, int, float]:
    url = base_url.rstrip("/") + "/chat/completions"
    messages: list[dict[str, str]] = []
    if system_prompt is not None:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if n is not None:
        payload["n"] = n
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    st, resp, ms = http_json(
        "POST",
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        payload=payload,
        timeout=90,
    )
    assert st == 200, f"LLM call failed ({url}, model={model}): HTTP {st} {resp}"
    resolved_model = str(resp.get("model", "")).strip()
    assert resolved_model == model or resolved_model.startswith(model), (
        f"Model mismatch at {url}: requested={model}, resolved={resolved_model}"
    )
    content = resp["choices"][0]["message"]["content"].strip()
    usage = resp.get("usage", {})
    p_tok = int(usage.get("prompt_tokens", 0))
    c_tok = int(usage.get("completion_tokens", 0))
    return content, resolved_model, p_tok, c_tok, ms


def run_reader(
    base_url: str,
    reader_url: str,
    reader_model: str,
    max_usd: float,
    state_path: Path,
    audit_path: Path | None,
) -> None:
    reader_key = require_env("READER_API_KEY")
    state = load_state(state_path)
    questions: list[dict[str, Any]] = state.get("questions", [])
    if not questions or "retrieved_items" not in questions[0]:
        raise RuntimeError(f"No recalled evidence in state file ({state_path}); run --step recall-verify first.")

    print("Configured destinations:")
    print(f"  Stage-S endpoint        -> {base_url} (Eval Key ONLY)")
    print(f"  Stage-A Reader endpoint -> {reader_url}")
    print(f"  Reader Model            -> {reader_model}\n")

    sys_prompt = (
        "You are a factual QA assistant answering questions strictly from retrieved dialogue sessions. "
        "Be concise and preserve exact ticket IDs, dates, numbers, and entities. When multiple sessions "
        "update or supersede an earlier plan or policy, use the most recent approved decision. If the "
        "retrieved evidence does not mention the requested information or lacks support for the question's "
        "premise, explicitly reply: \"Not mentioned in the conversations.\""
    )

    total_pt = 0
    total_ct = 0
    prior_judge_usd = float(state.get("judge_summary", {}).get("estimated_usd", 0.0))
    reader_usd = 0.0
    resolved_models: set[str] = set()

    for idx, q in enumerate(questions, start=1):
        context_blocks = [
            f"[Evidence {i+1} | {it['event_id']}]\n{it['excerpt']}"
            for i, it in enumerate(q["retrieved_items"][:20])
        ]
        user_prompt = (
            "Retrieved conversation excerpts:"
            + "\n\n"
            + "\n\n---\n\n".join(context_blocks)
            + f"\n\nQuestion: {q['question']}\nAnswer concisely:"
        )
        answer, resolved_model, pt, ct, ms = call_chat_completion(
            reader_url, reader_key, reader_model, sys_prompt, user_prompt, max_tokens=2048
        )
        resolved_models.add(resolved_model)
        cost = estimate_usd(reader_model, pt, ct)
        total_pt += pt
        total_ct += ct
        reader_usd += cost
        if prior_judge_usd + reader_usd > max_usd:
            raise RuntimeError(f"Estimated cost threshold exceeded: ${prior_judge_usd + reader_usd:.4f} > ${max_usd:.2f}")

        q["reader_model"] = resolved_model
        q["hypothesis"] = answer
        q["reader_prompt_tokens"] = pt
        q["reader_completion_tokens"] = ct
        q["reader_usd"] = round(cost, 6)
        q["reader_ms"] = round(ms, 1)
        preview = answer.replace("\n", " ")[:74]
        print(f"  [{idx:02d}/10] {q['item_id']} | {ms:6.0f} ms | {resolved_model} | tok={pt}+{ct} | A: {preview}")

    state["questions"] = questions
    state["reader_summary"] = {
        "reader_base_url": reader_url,
        "reader_model": reader_model,
        "resolved_models": sorted(resolved_models),
        "prompt_tokens": total_pt,
        "completion_tokens": total_ct,
        "estimated_usd": round(reader_usd, 6),
    }
    state["total_usd"] = round(prior_judge_usd + reader_usd, 6)
    save_state(state_path, state)

    print(
        f"\nStage-A Reader complete: 10/10 answered | model={','.join(sorted(resolved_models))} | "
        f"tokens={total_pt}+{total_ct} | est_cost=${reader_usd:.5f} (threshold ${max_usd:.2f})"
    )

    update_audit(
        audit_path,
        "step4_stage_a_reader",
        {
            "timestamp_utc": utc_now(),
            "reader_base_url": reader_url,
            "reader_model": reader_model,
            "resolved_models": sorted(resolved_models),
            "prompt_tokens": total_pt,
            "completion_tokens": total_ct,
            "estimated_usd": round(reader_usd, 6),
            "answers": [
                {
                    "item_id": q["item_id"],
                    "resolved_model": q["reader_model"],
                    "hypothesis": q["hypothesis"],
                    "prompt_tokens": q["reader_prompt_tokens"],
                    "completion_tokens": q["reader_completion_tokens"],
                    "reader_usd": q["reader_usd"],
                    "reader_ms": q["reader_ms"],
                }
                for q in questions
            ],
        },
    )


def parse_judge_json(raw_text: str) -> tuple[str, str]:
    cleaned = raw_text.strip()
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if m:
        obj = json.loads(m.group(0))
        label = str(obj.get("label", "")).strip().upper()
        reasoning = str(obj.get("reasoning", "")).strip()
        if label in ("CORRECT", "WRONG"):
            return label, reasoning
    upper = cleaned.upper()
    if "CORRECT" in upper and "WRONG" not in upper:
        return "CORRECT", cleaned
    if "WRONG" in upper and "CORRECT" not in upper:
        return "WRONG", cleaned
    raise ValueError(f"Ambiguous judge output: {raw_text}")


def run_judge(
    judge_url: str,
    judge_model: str,
    max_usd: float,
    state_path: Path,
    audit_path: Path | None,
) -> None:
    judge_key = require_env("JUDGE_API_KEY")
    state = load_state(state_path)
    questions: list[dict[str, Any]] = state.get("questions", [])
    if not questions or "hypothesis" not in questions[0]:
        raise RuntimeError(f"No reader hypotheses in state file ({state_path}); run --step reader first.")

    print(f"Stage-J Judge -> {judge_url} (model={judge_model}, Verifier's Own Key)\n")
    total_pt = 0
    total_ct = 0
    judge_usd = 0.0
    prior_usd = float(state.get("reader_summary", {}).get("estimated_usd", 0.0))
    resolved_models: set[str] = set()

    for idx, q in enumerate(questions, start=1):
        if q.get("is_unanswerable"):
            prompt = ABSTENTION_JUDGE_PROMPT.format(
                question=q["question"],
                hypothesis=q["hypothesis"],
            )
        else:
            gold = str(q["gold_answer"]).split(";")[0].strip() if int(q["category_id"]) == 3 else str(q["gold_answer"])
            prompt = ANSWERABLE_JUDGE_PROMPT.format(
                question=q["question"],
                gold=gold,
                hypothesis=q["hypothesis"],
            )
        raw, resolved_model, pt, ct, ms = call_chat_completion(
            judge_url,
            judge_key,
            judge_model,
            None,
            prompt,
            json_mode=True,
            max_tokens=256,
            n=1,
        )
        resolved_models.add(resolved_model)
        label, reasoning = parse_judge_json(raw)
        cost = estimate_usd(judge_model, pt, ct)
        total_pt += pt
        total_ct += ct
        judge_usd += cost
        if prior_usd + judge_usd > max_usd:
            raise RuntimeError(f"Estimated cost threshold exceeded: ${prior_usd + judge_usd:.4f} > ${max_usd:.2f}")

        q["judge_model"] = resolved_model
        q["judge_verdict"] = label
        q["judge_reasoning"] = reasoning
        q["raw_judge_text"] = raw
        q["score"] = 1 if label == "CORRECT" else 0
        q["judge_prompt_tokens"] = pt
        q["judge_completion_tokens"] = ct
        q["judge_usd"] = round(cost, 6)

    correct_cnt = sum(int(q["score"]) for q in questions)
    recall_latencies = [float(q["server_recall_ms"]) for q in questions]
    reader_sum = state.get("reader_summary", {})
    total_cost = prior_usd + judge_usd

    print(f"{'item_id':<14} {'category':<12} {'verify_ok':<10} {'recall_ms':>9} {'judge_verdict':<14} {'score':>5}")
    print("-" * 70)
    for q in questions:
        print(
            f"{q['item_id']:<14} {q['category_name']:<12} {str(q['verify_ok']):<10} "
            f"{q['server_recall_ms']:>9.2f} {q['judge_verdict']:<14} {q['score']:>5}"
        )
    print("-" * 70)
    print(
        f"Score: {correct_cnt}/{len(questions)} ({(correct_cnt/len(questions))*100:.1f}%) | "
        f"Verify: {sum(1 for q in questions if q['sha256_match'])}/10 | "
        f"Recall P50={percentile(recall_latencies, 50):.2f} ms P95={percentile(recall_latencies, 95):.2f} ms"
    )
    print(
        f"Stage-A Reader ({','.join(reader_sum.get('resolved_models', [reader_sum.get('reader_model', 'n/a')]))}): "
        f"{reader_sum.get('prompt_tokens', 0)}+{reader_sum.get('completion_tokens', 0)} tok (${prior_usd:.5f})"
    )
    print(
        f"Stage-J Judge  ({','.join(sorted(resolved_models))}): "
        f"{total_pt}+{total_ct} tok (${judge_usd:.5f})"
    )
    print(f"Estimated combined model cost: ${total_cost:.5f} / ${max_usd:.2f} threshold")

    state["questions"] = questions
    state["judge_summary"] = {
        "judge_base_url": judge_url,
        "judge_model": judge_model,
        "resolved_models": sorted(resolved_models),
        "prompt_tokens": total_pt,
        "completion_tokens": total_ct,
        "estimated_usd": round(judge_usd, 6),
        "correct": correct_cnt,
        "total": len(questions),
    }
    state["total_usd"] = round(total_cost, 6)
    save_state(state_path, state)

    update_audit(
        audit_path,
        "step5_stage_j_judge",
        {
            "timestamp_utc": utc_now(),
            "judge_base_url": judge_url,
            "judge_model": judge_model,
            "resolved_models": sorted(resolved_models),
            "correct": correct_cnt,
            "total": len(questions),
            "accuracy": round(correct_cnt / len(questions), 4),
            "prompt_tokens": total_pt,
            "completion_tokens": total_ct,
            "judge_usd": round(judge_usd, 6),
            "total_llm_usd": round(total_cost, 6),
            "results": [
                {
                    "item_id": q["item_id"],
                    "category_name": q["category_name"],
                    "verify_ok": q["verify_ok"],
                    "server_recall_ms": q["server_recall_ms"],
                    "resolved_judge_model": q["judge_model"],
                    "judge_verdict": q["judge_verdict"],
                    "judge_reasoning": q["judge_reasoning"],
                    "raw_judge_text": q["raw_judge_text"],
                    "score": q["score"],
                    "judge_prompt_tokens": q["judge_prompt_tokens"],
                    "judge_completion_tokens": q["judge_completion_tokens"],
                    "judge_usd": q["judge_usd"],
                }
                for q in questions
            ],
        },
    )


def run_check_revoked(base_url: str, state_path: Path, audit_path: Path | None) -> None:
    eval_key = require_env("LMOS_EVAL_KEY")
    state = load_state(state_path)
    scope = str(state.get("write_scope") or DEFAULT_SCOPE)
    st, body, ms = http_json(
        "POST",
        f"{base_url}/v2/memories/recall",
        headers={"Authorization": f"Bearer {eval_key}", "X-LMOS-Runtime": "custom"},
        payload={"query": "post-revoke check", "read_scopes": [scope], "top_k": 5},
    )
    assert st == 401, f"Expected HTTP 401 after revocation, got {st}: {body}"
    print(f"POST {base_url}/v2/memories/recall (revoked key) -> HTTP {st} ({ms:.1f} ms)")
    print(json.dumps(body, indent=2, ensure_ascii=False))
    update_audit(
        audit_path,
        "step6_post_revoke_401",
        {
            "timestamp_utc": utc_now(),
            "http_status": st,
            "latency_ms": round(ms, 2),
            "body": body,
        },
    )


def run_exception_checks(base_url: str, state_path: Path, audit_path: Path | None) -> None:
    eval_key = require_env("LMOS_EVAL_KEY")
    state = load_state(state_path)
    scope = str(state.get("write_scope") or DEFAULT_SCOPE)
    results: dict[str, Any] = {"timestamp_utc": utc_now()}

    # 1a) Missing Authorization header -> 401
    st_missing, body_missing, _ = http_json("GET", f"{base_url}/v2/memories/scopes")
    assert st_missing == 401, f"Missing auth expected 401, got {st_missing}"
    results["missing_auth_401"] = {"status": st_missing, "body": body_missing}

    # 1b) A fresh unissued credential must fail authentication.
    st_bad, body_bad, _ = http_json(
        "POST",
        f"{base_url}/v2/memories/recall",
        headers={"Authorization": f"Bearer {secrets.token_urlsafe(24)}"},
        payload={"query": "probe", "read_scopes": [scope], "top_k": 1},
    )
    assert st_bad == 401, f"Invalid auth expected 401, got {st_bad}"
    results["invalid_auth_401"] = {"status": st_bad, "body": body_bad}

    # 2) Same Idempotency-Key replay (200) + payload conflict (409)
    idem = f"walkthrough-idem-check-{int(time.time())}"
    hdrs = {
        "Authorization": f"Bearer {eval_key}",
        "Idempotency-Key": idem,
        "X-LMOS-Consistency": "strong",
        "X-LMOS-Runtime": "custom",
    }
    probe_payload = {"write_scope": scope, "raw_payload": f"Idempotency probe {idem}", "classification": "internal"}
    st_i1, b_i1, _ = http_json("POST", f"{base_url}/v2/memories/ingest", headers=hdrs, payload=probe_payload)
    assert st_i1 in (200, 201)
    st_i2, b_i2, _ = http_json("POST", f"{base_url}/v2/memories/ingest", headers=hdrs, payload=probe_payload)
    assert st_i2 == 200 and b_i2.get("idempotency_replayed") is True
    p_conflict = {"write_scope": scope, "raw_payload": f"Idempotency probe {idem} MUTATED", "classification": "internal"}
    st_409, b_409, _ = http_json("POST", f"{base_url}/v2/memories/ingest", headers=hdrs, payload=p_conflict)
    assert st_409 == 409 and b_409.get("error_code") == "IDEMPOTENCY_PAYLOAD_CONFLICT"

    results["idempotency_replay_200"] = {"status": st_i2, "body": b_i2}
    results["idempotency_conflict_409"] = {"status": st_409, "body": b_409}

    print("=== Exception Path 1: Missing/Invalid Authorization (401) ===")
    print(json.dumps(body_bad, indent=2, ensure_ascii=False))
    print("\n=== Exception Path 2: Idempotency-Key Conflict (409) ===")
    print(json.dumps(b_409, indent=2, ensure_ascii=False))
    update_audit(audit_path, "exception_checks", results)


def main() -> int:
    ap = argparse.ArgumentParser(description="UAMP v0.2.0 10-question S/A/J walkthrough")
    ap.add_argument("--url", default=os.environ.get("LMOS_EVAL_URL"))
    ap.add_argument(
        "--step",
        choices=["health", "ingest", "recall-verify", "reader", "judge", "check-revoked", "exception-checks", "all"],
        default="all",
    )
    ap.add_argument("--fixture", type=Path, default=None, help="Path to custom UAMP walkthrough fixture JSON")
    ap.add_argument("--state-file", type=Path, default=Path(".eval_cache/walkthrough_state.json"))
    ap.add_argument("--audit-out", type=Path, default=None)
    ap.add_argument(
        "--reader-url",
        default=os.environ.get("READER_BASE_URL"),
    )
    ap.add_argument("--reader-model", default=os.environ.get("READER_MODEL", "deepseek-v4.1-flash-1017"))
    ap.add_argument("--judge-url", default=os.environ.get("JUDGE_BASE_URL"))
    ap.add_argument("--judge-model", default=os.environ.get("JUDGE_MODEL", "gpt-4o-2024-08-06"))
    ap.add_argument("--max-usd", type=float, default=0.50)
    args = ap.parse_args()

    # Check the required destinations before sending even the first request.
    destinations = [("--url or LMOS_EVAL_URL", args.url)]
    if args.step in ("reader", "all"):
        destinations.append(("--reader-url or READER_BASE_URL", args.reader_url))
    if args.step in ("judge", "all"):
        destinations.append(("--judge-url or JUDGE_BASE_URL", args.judge_url))
    for option, value in destinations:
        endpoint = urllib.parse.urlsplit(value or "")
        if (endpoint.scheme not in ("https", "http") or not endpoint.hostname
                or endpoint.username is not None or endpoint.query or endpoint.fragment):
            ap.error(f"Set {option} to an approved service address without credentials or query")
    base_url = args.url.rstrip("/")
    if args.step in ("health", "all"):
        run_health(base_url, args.audit_out)
    if args.step in ("ingest", "all"):
        run_ingest(base_url, args.fixture, args.state_file, args.audit_out)
    if args.step in ("recall-verify", "all"):
        run_recall_verify(base_url, args.state_file, args.audit_out)
    if args.step in ("reader", "all"):
        run_reader(base_url, args.reader_url, args.reader_model, args.max_usd, args.state_file, args.audit_out)
    if args.step in ("judge", "all"):
        run_judge(args.judge_url, args.judge_model, args.max_usd, args.state_file, args.audit_out)
    if args.step == "check-revoked":
        run_check_revoked(base_url, args.state_file, args.audit_out)
    if args.step == "exception-checks":
        run_exception_checks(base_url, args.state_file, args.audit_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
