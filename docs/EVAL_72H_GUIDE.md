# 72-Hour Isolated Black-Box Evaluation Guide (`eval.longmemos.com`)

**Protocol:** UAMP `v0.2.0` (`OpenAPI 3.1.0`) · **Gateway Endpoint:** `https://eval.longmemos.com` · **Core Fingerprint Prefix:** `6fe5dc92` (full SHA-256: `6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`)

> **Languages:** English (this file) | [日本語](./EVAL_72H_GUIDE.ja.md) | [简体中文](./EVAL_72H_GUIDE.zh-CN.md)

This guide walks an independent third-party evaluator through a complete, reproducible **10-question end-to-end verification** on `https://eval.longmemos.com` using a self-contained public verification fixture (`examples/fixtures/uamp_walkthrough_10q.json`), zero external Python dependencies, and strict **Stage-S / Stage-A / Stage-J** physical key isolation.

> **Evaluation Scope Note:** The built-in 10-question fixture (`uamp-protocol-walkthrough-v1`) is designed solely for a **3-minute protocol, S/A/J physical key isolation, and SHA-256 verification walkthrough** (`top_k=20`, 140 turns, no external dataset downloads). Full 10,957-question longitudinal benchmark scores reside in [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks). External verifiers can pass `--fixture <path>` to evaluate any custom JSON or JSONL dataset end to end.

---

## 1. Zero-Trust Architecture: S / A / J Physical Separation

LongMemOS separates deterministic memory storage & retrieval (**Stage-S**) from downstream LLM answer generation (**Stage-A**) and LLM judging (**Stage-J**):

| Stage | Execution Location | Endpoint Called | Credential Used | Data Sent & Isolation Boundary |
| :--- | :--- | :--- | :--- | :--- |
| **Stage-S** (Memory Ingest, Recall, SHA-256 Verify) | Remote Tokyo Sandbox (`eval.longmemos.com`) | `https://eval.longmemos.com/v2/memories/*` | `LMOS_EVAL_KEY` (`72h` scoped token) | **Destination 1 (`eval.longmemos.com`):** Receives ingested dialogue turns, recall queries, and verify byte spans/hashes. **0 LLM calls / 0 embeddings** on write & index path; container has no outbound internet egress; expires & purges to `0` bytes after 72h or manual revocation. |
| **Stage-A** (Reader Inference) | **Verifier's Machine -> `READER_BASE_URL`** | Verifier's configured Reader LLM endpoint (`READER_BASE_URL`, default `deepseek-v4.1-flash-1017` or switchable via env var to any compliant/local model) | `READER_API_KEY` (Verifier's own key) | **Destination 2 (`READER_BASE_URL`):** Called directly from the verifier's machine; sends the **question + up to 20 recalled plain-text excerpts and evidence IDs (`event_id`)**. **`READER_API_KEY`, generated answers, reference answers, and judge scores are never sent to `eval.longmemos.com`.** |
| **Stage-J** (Judge Scoring) | **Verifier's Machine -> `JUDGE_BASE_URL`** | Verifier's configured Judge LLM endpoint (`JUDGE_BASE_URL`, default `gpt-4o-2024-08-06` or switchable via env var to any compliant/local model) | `JUDGE_API_KEY` (Verifier's own key) | **Destination 3 (`JUDGE_BASE_URL`):** Called directly from the verifier's machine; sends the **question, Stage-A generated answer, and reference answer (for answerable items)**. **`JUDGE_API_KEY`, generated answers, reference answers, and judge scores are never sent to `eval.longmemos.com`.** |

> **Data Destinations & Confidential `--fixture` Warning:**
> - **Explicit Three-Destination Routing:** Verifier LLM API keys (`READER_API_KEY` / `JUDGE_API_KEY`), generated answers, reference answers, and judge scores are **never** transmitted to `eval.longmemos.com`. All outbound data flows across three explicit destinations: **(1) Stage-S** (`eval.longmemos.com` Tokyo sandbox), **(2) Stage-A** (`READER_BASE_URL`: question + up to 20 recalled excerpts & evidence IDs), and **(3) Stage-J** (`JUDGE_BASE_URL`: question + generated answer + reference answer for answerable items).
> - **Endpoint Override & Synthetic Default:** Both `READER_BASE_URL` and `JUDGE_BASE_URL` can be switched via environment variables to your own compliant enterprise endpoints or local models. The default walkthrough uses the synthetic fictional fixture **`Project Horizon`** (`examples/fixtures/uamp_walkthrough_10q.json`).
> - **Confidential Data Policy (`--fixture <path>`):** If you pass internal or confidential data via `--fixture <path>`, confirm compliance across all three destinations (`Stage-S`, `Stage-A`, `Stage-J`) beforehand, or email **`eval@longmemos.com`** to request an **NDA offline air-gapped binary evaluation environment** (zero network egress).

**Why no core source code or bare binary download is required for black-box verification:**
- The commercial core engine (`6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`) runs in an isolated read-only sandbox behind `eval.longmemos.com`.
- Every `/v2/health` probe attests `"core_binary_sha256_prefix": "6fe5dc92"`, `"embedded_models": false`, and `"write_path_llm_calls": 0`.
- Every recalled item carries a `sha256_digest` and `utf8_byte_span` verified live via `/v2/memories/verify` and recomputed locally on your machine to prove zero tampering between ingest and recall.

---

## 2. Self-Contained Verification Fixture & 10-Question Selection

All **140 dialogue turns** (across 7 sessions of the fictional `Project Horizon` engineering collaboration) and 10 fixed verification questions are bundled in [`examples/fixtures/uamp_walkthrough_10q.json`](../examples/fixtures/uamp_walkthrough_10q.json) (`fixture_id: uamp-protocol-walkthrough-v1`, zero external downloads required):

| # | `item_id` | Category | Verification Focus |
|---:|---|---|---|
| 1 | `uamp_q01` | `factual-id` | Exact audit ticket ID & compliance standard (`SEC-4829`, `SOC 2 Type II`) |
| 2 | `uamp_q02` | `factual-id` | Exact edge sensor SKU & firmware version (`HZN-420B`, `v3.4.2`) |
| 3 | `uamp_q03` | `temporal` | Relative weekday-to-date resolution (`2026-03-23`) |
| 4 | `uamp_q04` | `temporal` | Rescheduled cutover date resolution (`2026-05-04`) |
| 5 | `uamp_q05` | `state-update` | Superseding region change tracking (`eu-central-1` Frankfurt) |
| 6 | `uamp_q06` | `state-update` | Superseding retention policy change (`30 days`) |
| 7 | `uamp_q07` | `multi-cue` | Multi-constraint synthesis across budget & dietary sessions |
| 8 | `uamp_q08` | `multi-cue` | Cross-session multi-region budget aggregation (`$12,000/month`) |
| 9 | `uamp_q09` | `abstention` | False-premise / unmentioned salary bonus abstention |
| 10 | `uamp_q10` | `abstention` | False-premise / unmentioned travel booking abstention |

---

## 3. Prerequisites (Clean-Room Python 3.9+ Stdlib Only)

[`examples/eval_10q_walkthrough.py`](../examples/eval_10q_walkthrough.py) uses **only the Python standard library**—zero third-party `pip` packages are needed.

Set your credentials in environment variables (`LMOS_EVAL_KEY` from `eval@longmemos.com`, plus your own `READER_API_KEY` and `JUDGE_API_KEY`):

```bash
python -m venv .venv
export LMOS_EVAL_KEY="lmos_eval_***REDACTED***"
export READER_BASE_URL="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
export READER_MODEL="deepseek-v4.1-flash-1017"
export READER_API_KEY="sk-***REDACTED***"
export JUDGE_BASE_URL="https://aihubmix.com/v1"
export JUDGE_MODEL="gpt-4o-2024-08-06"
export JUDGE_API_KEY="sk-***REDACTED***"
```

```powershell
python -m venv .venv
$env:LMOS_EVAL_KEY = "lmos_eval_***REDACTED***"
$env:READER_BASE_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
$env:READER_MODEL = "deepseek-v4.1-flash-1017"
$env:READER_API_KEY = "sk-***REDACTED***"
$env:JUDGE_BASE_URL = "https://aihubmix.com/v1"
$env:JUDGE_MODEL = "gpt-4o-2024-08-06"
$env:JUDGE_API_KEY = "sk-***REDACTED***"
```

*(Both `READER_BASE_URL` and `JUDGE_BASE_URL` can be switched via environment variables to your own OpenAI-compatible enterprise-compliant endpoint or local model endpoint; the walkthrough verifies that the API response `model` field matches your requested `READER_MODEL` and `JUDGE_MODEL`.)*

---

## 4. Six-Step Live Walkthrough

### Step 1 — Anonymous Health Check, Core Fingerprint & `401` Guard

Verify TLS 1.3 transport, confirm `uamp_spec_version: "0.2.0"`, `core_binary_sha256_prefix: "6fe5dc92"`, `embedded_models: false`, `write_path_llm_calls: 0`, and confirm unauthenticated requests are rejected with `HTTP 401`:

```bash
curl -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

```powershell
curl.exe -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

![Step 1 Health and 401 Guard](./assets/eval-walkthrough/01_health_and_401_guard.png)

---

### Step 2 — Stage-S Turn-Level Ingest (140 Turns, `0`-LLM Persistence)

Load the bundled `uamp_walkthrough_10q.json` fixture (or pass `--fixture <path>` for a custom JSON/JSONL dataset) and ingest all **140 dialogue turns** across 7 sessions (`Project Horizon`, preserving each turn's original RFC3339 session timestamp and speaker) into `https://eval.longmemos.com/v2/memories/ingest` with `X-LMOS-Consistency: strong` and deterministic `Idempotency-Key` headers:

```bash
python examples/eval_10q_walkthrough.py --step ingest
```

```powershell
python examples/eval_10q_walkthrough.py --step ingest
```

![Step 2 Stage-S Turn-Level Ingest](./assets/eval-walkthrough/02_stage_s_ingest.png)

---

### Step 3 — Stage-S Native Recall (`top_k=20`) & Double SHA-256 Verification

Run single-shot native UAMP recall (`/v2/memories/recall`, `top_k=20`) for all 10 questions and verify every top evidence span via `/v2/memories/verify` plus local SHA-256 recomputation (`10/10 verify_ok=true`, `sha256_match=true`, server recall `P50=63.84 ms`, `P95=69.03 ms`):

```bash
python examples/eval_10q_walkthrough.py --step recall-verify
```

```powershell
python examples/eval_10q_walkthrough.py --step recall-verify
```

![Step 3 Stage-S Recall and Double SHA-256 Verify](./assets/eval-walkthrough/03_stage_s_recall_and_verify.png)

---

### Step 4 — Zero-Trust Boundary: Stage-A Local Reader (`deepseek-v4.1-flash-1017`)

The walkthrough script reads the verified plain-text turns locally and sends only the question plus up to 20 recalled excerpts and evidence IDs (`event_id`) directly to **your** configured Reader endpoint (`READER_BASE_URL` with `READER_API_KEY`, verified response model `deepseek-v4.1-flash-1017`). Your LLM keys, generated answers, reference answers, and judge scores are never sent to `eval.longmemos.com`:

```bash
python examples/eval_10q_walkthrough.py --step reader
```

```powershell
python examples/eval_10q_walkthrough.py --step reader
```

![Step 4 Stage-A Local Reader](./assets/eval-walkthrough/04_stage_a_local_reader.png)

---

### Step 5 — Stage-J Local Judge (`gpt-4o-2024-08-06`) & 10-Question Summary

Your local Judge model (`gpt-4o-2024-08-06`) scores all 10 answers (`10/10 = 100.0%` under native single-shot `top_k=20` recall without client-side query expansion, `10/10` SHA-256 verified, combined Stage-A + Stage-J local token cost `$0.01485`):

```bash
python examples/eval_10q_walkthrough.py --step judge
```

```powershell
python examples/eval_10q_walkthrough.py --step judge
```

![Step 5 Stage-J Judge and Summary](./assets/eval-walkthrough/05_stage_j_judge_and_summary.png)

---

### Step 6 — Key Revocation, 0-Byte Purge & Post-Revoke `401` Verification

When evaluation ends (or immediately upon manual revocation at 72h expiry), the gateway operator revokes the key and purges the isolated sandbox directory to `0` bytes. Any subsequent request with the revoked key immediately fails with `HTTP 401`:

```bash
python examples/eval_10q_walkthrough.py --step check-revoked
```

```powershell
python examples/eval_10q_walkthrough.py --step check-revoked
```

![Step 6 Revoke Purge 401 Check](./assets/eval-walkthrough/06_revoke_purge_401_check.png)

---

## 5. Exception Paths & Troubleshooting (`401` & `409`)

You can run both automated exception checks directly:

```bash
python examples/eval_10q_walkthrough.py --step exception-checks
```

```powershell
python examples/eval_10q_walkthrough.py --step exception-checks
```

### A. Missing or Invalid `Authorization` Header (`HTTP 401`)

Omitting `Authorization: Bearer <LMOS_EVAL_KEY>` or passing an invalid/revoked key returns RFC 7807 `application/problem+json` with `error_code: "AUTH_INVALID_TOKEN"`:

```bash
curl -sS -X POST https://eval.longmemos.com/v2/memories/recall \
  -H "Content-Type: application/json" \
  -d '{"query":"auth probe","top_k":1}' | python -m json.tool
```

```powershell
'{"query":"auth probe","top_k":1}' | curl.exe -sS -X POST https://eval.longmemos.com/v2/memories/recall -H "Content-Type: application/json" --data-binary "@-" | python -m json.tool
```

Observed response (`401 Unauthorized`):

```json
{
  "detail": "missing or malformed bearer token",
  "error_code": "AUTH_INVALID_TOKEN",
  "instance": "/v2/memories/recall",
  "status": 401,
  "title": "Unauthorized",
  "type": "https://uamp.longmemos.com/errors/auth-invalid-token"
}
```

### B. Reusing `Idempotency-Key` with a Different Payload (`HTTP 409`)

- Re-sending the **identical** payload with the same `Idempotency-Key` safely returns `HTTP 200` with `"idempotency_replayed": true` and the original receipt.
- Reusing the **same** `Idempotency-Key` with a **modified** payload returns `HTTP 409` (`IDEMPOTENCY_PAYLOAD_CONFLICT`):

```json
{
  "detail": "Idempotency-Key reused with different payload",
  "error_code": "IDEMPOTENCY_PAYLOAD_CONFLICT",
  "instance": "/v2/memories/ingest",
  "status": 409,
  "title": "Idempotency Conflict",
  "type": "https://uamp.longmemos.com/errors/idempotency-payload-conflict"
}
```

**Resolution:** Derive `Idempotency-Key` deterministically from `(scope, turn_id, sha256(raw_payload)[:12])` or generate a fresh UUIDv7 whenever the payload changes.

---

## 6. Request a 72-Hour Evaluation Key & FAQ

- **How to request a 72h key:** Email **`eval@longmemos.com`** with your organization/project identifier and preferred test window. You will receive a single scoped `LMOS_EVAL_KEY` valid for 72 hours (`50,000` events, `200 MiB`, `20 QPS`, `top_k <= 100`).
- **Can I test my own private dataset or use `curl` / my own client?** Yes. Pass `--fixture <path>` with any custom JSON or JSONL file matching the bundled fixture schema, or call endpoints directly with `curl`, the zero-dependency Python/TypeScript SDKs in `sdks/`, or your own HTTP client (every UAMP endpoint conforms strictly to [`uamp-spec/openapi.yaml`](../uamp-spec/openapi.yaml)). Note that the default walkthrough uses the synthetic `Project Horizon` fixture; if passing internal or confidential data via `--fixture <path>`, confirm compliance across all three data destinations (**Stage-S** `eval.longmemos.com`, **Stage-A** `READER_BASE_URL`, **Stage-J** `JUDGE_BASE_URL`) first — switching `READER_BASE_URL` / `JUDGE_BASE_URL` to your compliant or local model endpoints as needed — or email **`eval@longmemos.com`** for an **NDA offline air-gapped binary evaluation environment**. For full 10,957-question longitudinal benchmark scores, see [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks).
- **How can I prove my LLM API keys, generated answers, reference answers, and judge scores never reach `eval.longmemos.com`?** Run `tcpdump`, Wireshark, or an outbound HTTP proxy (`HTTPS_PROXY`) while executing Steps 2–5: traffic carrying `LMOS_EVAL_KEY` goes exclusively to **Stage-S** (`eval.longmemos.com`), while **Stage-A** (`READER_API_KEY`, question + up to 20 recalled excerpts & evidence IDs) and **Stage-J** (`JUDGE_API_KEY`, question + generated answer + reference answer for answerable items) go exclusively to your configured `READER_BASE_URL` / `JUDGE_BASE_URL` hosts.
- **What happens to my ingested data after 72 hours?** An hourly purge timer and manual revocation (`--purge`) permanently shred expired tenant sandboxes on disk (`0` residual bytes).
