# LongMemOS Universal Auditable Memory Protocol (UAMP) — v0.2 Public Specification & SDKs

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)
[![OpenAPI 3.1](https://img.shields.io/badge/OpenAPI-3.1.0-green.svg)](./uamp-spec/openapi.yaml)
[![Zero External Dependencies](https://img.shields.io/badge/Dependencies-Zero-brightgreen.svg)](#sdks)
[![arXiv](https://img.shields.io/badge/arXiv-2612.04831-b31b1b.svg)](https://arxiv.org/abs/2612.04831)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24623205.svg)](https://doi.org/10.5281/zenodo.24623205)

Public protocol contract, zero-dependency Python & TypeScript SDKs, and Standard Model Context Protocol (MCP) adapter metadata for **LongMemOS UAMP v0.2**.

**Technical Report:** *LongMemOS: Zero-LLM-Write Deterministic Long-Term Memory for Enterprise AI Agents* — [`arXiv:2612.04831`](https://arxiv.org/abs/2612.04831) ([PDF](https://arxiv.org/pdf/2612.04831) · DOI: [`10.48550/arXiv.2612.04831`](https://doi.org/10.48550/arXiv.2612.04831)) | [Zenodo Mirror (`10.5281/zenodo.24623205`)](https://doi.org/10.5281/zenodo.24623205)

**72-Hour Black-Box Blind Eval Walkthrough (10-Question Self-Contained Fixture):** [English Guide](./docs/EVAL_72H_GUIDE.md) | [日本語ガイド](./docs/EVAL_72H_GUIDE.ja.md) | [简体中文实操指南](./docs/EVAL_72H_GUIDE.zh-CN.md)

---

## Repository Contents

| Path | Description |
| :--- | :--- |
| [`uamp-spec/openapi.yaml`](./uamp-spec/openapi.yaml) | Canonical OpenAPI 3.1.0 Data Plane specification (`/v2/health`, `/v2/memories/ingest`, `/v2/memories/recall`, `/v2/memories/verify`, `/v2/memories/scopes`) with RFC 7807 `ProblemDetails`. |
| [`openapi.yaml`](./openapi.yaml) | Root mirror of `uamp-spec/openapi.yaml` (preserved for `v0.1` raw-URL compatibility). |
| [`sdks/python/`](./sdks/python/README.md) | Zero-dependency synchronous (`UampClient`) & async (`AsyncUampClient`) Python 3.9+ SDK with `BoundedRetryQueue`. |
| [`sdks/typescript/`](./sdks/typescript/README.md) | Zero-dependency ESM/CommonJS TypeScript SDK (`@longmemos/uamp-client`) for Node 20+ using native `fetch` and `node:crypto`. |
| [`lmos-mcp/`](./lmos-mcp/README.md) | Model Context Protocol (MCP JSON-RPC 2.0) tool schemas (`manifest.json`), configuration examples (`mcp-config.example.json`), and usage docs for `stdio` & `sse` transports. |
| [`docs/EVAL_72H_GUIDE.md`](./docs/EVAL_72H_GUIDE.md) | End-to-end 72-hour black-box blind evaluation walkthrough ([日本語ガイド](./docs/EVAL_72H_GUIDE.ja.md) / [简体中文指南](./docs/EVAL_72H_GUIDE.zh-CN.md)) demonstrating Stage-S/A/J physical key isolation and SHA-256 verification. |
| [`examples/eval_10q_walkthrough.py`](./examples/eval_10q_walkthrough.py) | Zero-dependency Python walkthrough runner paired with the synthetic `Project Horizon` 10-question protocol fixture [`examples/fixtures/uamp_walkthrough_10q.json`](./examples/fixtures/uamp_walkthrough_10q.json) (supports `--fixture <path>`; see the guide's 3-destination data boundary & confidential-fixture NDA air-gapped notice before using internal data). |

---

## Key Protocol Guarantees (UAMP v0.2)

- **Write-Single / Read-Merge Scope URI Authorization**: Hierarchical tenant isolation (`org:<id>/dept:<dept>/...`) pre-filtered prior to retrieval ranking, paired with classification ceilings (`public`, `internal`, `confidential`, `restricted`).
- **Strong Read-After-Write Consistency**: `X-LMOS-Consistency: strong` WAL commit barrier ensures ingested turns are immediately queryable on `/v2/memories/recall`.
- **Atomic Deduplication (`Idempotency-Key`)**: Deterministic SHA-256 or client-supplied UUIDv7 keys prevent duplicate writes across proxy/agent retries and detect conflicting payload reuse (`HTTP 409 IDEMPOTENCY_PAYLOAD_CONFLICT`).
- **Live Cryptographic Verification**: `/v2/memories/verify` recomputes live SHA-256 digests over immutable UTF-8 text or byte spans without external model inference.
- **Zero Embedded Inference Models**: The UAMP data plane runs strictly offline with deterministic retrieval and microsecond-scale startup.

---

## Quickstart

### 30-Second Live Sandbox (https://sandbox.longmemos.com)

Verify the **LongMemOS sandbox core (zero write-time generative LLM, zero embedded models; commercial engine closed-source)** over **UAMP v0.2.0** in 30 seconds:

1. Open <https://sandbox.longmemos.com>, complete **Cloudflare Turnstile**, and sign in via **GitHub OAuth** (`read:user` only, account age >= 7 days) to receive a one-time API key locked to `org:sandbox/user:<uid>` (`2 QPS`, max concurrency `2`, `300 req/day`, `top_k <= 10`, `8 KiB` max payload, `1,000 events / 10 MiB` cap, `14-day` inactivity shred, `0` artificial sleep; check usage via `GET /v2/usage`).
2. Minimal `curl` write + recall:

```bash
export LMOS_SANDBOX_KEY="<YOUR_SANDBOX_KEY>"
export LMOS_SCOPE="org:sandbox/user:<UID>"

curl -sS -X POST "https://sandbox.longmemos.com/v2/memories/ingest" \
  -H "Authorization: Bearer $LMOS_SANDBOX_KEY" \
  -H "Content-Type: application/json" \
  -H "X-LMOS-Consistency: strong" \
  -H "Idempotency-Key: quickstart-turn-001" \
  -d "{\"write_scope\":\"$LMOS_SCOPE\",\"classification\":\"internal\",\"raw_payload\":\"Policy v2: Maintenance window moved to Sunday 03:00 UTC.\"}"

curl -sS -X POST "https://sandbox.longmemos.com/v2/memories/recall" \
  -H "Authorization: Bearer $LMOS_SANDBOX_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"maintenance window\",\"read_scopes\":[\"$LMOS_SCOPE\"],\"top_k\":5}"
```

3. Zero-dependency Python 3 (`ingest` -> `recall` -> UTF-8 SHA-256 `verify`):

```python
import hashlib, json, os, urllib.request

BASE = "https://sandbox.longmemos.com"
KEY = os.environ["LMOS_SANDBOX_KEY"]
SCOPE = os.environ["LMOS_SCOPE"]
TEXT = "Policy v2: Maintenance window moved to Sunday 03:00 UTC."

def call(path, payload, extra_headers=None):
    headers = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", **(extra_headers or {})}
    req = urllib.request.Request(f"{BASE}{path}", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))

ing = call("/v2/memories/ingest", {"write_scope": SCOPE, "classification": "internal", "raw_payload": TEXT},
           {"X-LMOS-Consistency": "strong", "Idempotency-Key": "py-verify-001"})
assert ing["payload_sha256"] == hashlib.sha256(TEXT.encode("utf-8")).hexdigest()

rec = call("/v2/memories/recall", {"query": "maintenance window", "read_scopes": [SCOPE], "top_k": 5})
item = rec["items"][0]
ver = call("/v2/memories/verify", {
    "event_id": item["event_id"],
    "expected_sha256": item["sha256_digest"],
    "utf8_byte_span": item["utf8_byte_span"],
})
assert ver["verified"] is True
assert ver["recomputed_sha256"] == hashlib.sha256(ver["raw_span_text"].encode("utf-8")).hexdigest()
print("VERIFIED:", item["event_id"], ver["recomputed_sha256"])
```

### Python SDK

```bash
cd sdks/python
python3 -m unittest discover -s tests -v
```

```python
from uamp_client import UampClient, IngestRequest, RecallRequest, BoundedRetryQueue

client = UampClient(
    base_url="http://127.0.0.1:8787",
    token="<TOKEN>",
    runtime="custom",
    consistency="strong",
    retry_queue=BoundedRetryQueue(max_size=1000),
)

receipt = client.ingest(
    IngestRequest(
        write_scope="org:acme/dept:engineering",
        raw_payload="Maintenance window scheduled Sunday 02:00 UTC.",
        classification="internal",
    )
)
res = client.recall(
    RecallRequest(
        query="maintenance window",
        read_scopes=["org:acme/dept:engineering"],
        top_k=5,
    )
)
print(receipt.event_id, len(res.items))
```

### TypeScript / Node.js SDK

```bash
cd sdks/typescript
node --test test/client.test.mjs
```

```js
import { UampClient, BoundedRetryQueue } from "@longmemos/uamp-client";

const client = new UampClient({
  baseUrl: "http://127.0.0.1:8787",
  token: "<TOKEN>",
  runtime: "custom",
  consistency: "strong",
  retryQueue: new BoundedRetryQueue({ maxSize: 1000 }),
});

const receipt = await client.ingest({
  write_scope: "org:acme/dept:engineering",
  raw_payload: "Maintenance window scheduled Sunday 02:00 UTC.",
  classification: "internal",
});
console.log(receipt.event_id, receipt.logical_seq);
```

### MCP Adapter (`lmos-mcp`)

See [`lmos-mcp/README.md`](./lmos-mcp/README.md) and [`lmos-mcp/mcp-config.example.json`](./lmos-mcp/mcp-config.example.json) to register `memory_recall`, `memory_ingest`, `memory_verify_evidence`, and `memory_list_scopes` over `stdio` or HTTP/SSE.

---

## Stability Roadmap, SemVer 2.0 & Interface Portability

UAMP decouples **application and agent orchestration code** from any single memory backend so teams can swap models and runtimes while keeping verifiable memory interfaces consistent. To give enterprise teams and system integrators predictable long-term contracts, UAMP follows a three-stage stabilization schedule and explicit architectural boundaries.

### 1. Three-Stage Specification Roadmap

| Version | Target Window | Scope & Compatibility |
| :--- | :--- | :--- |
| **`v0.2.x`** *(Current)* | Live | Stable 8-tool core data-plane contract (`ingest` / `recall` / `verify` / versioning primitives) with Python and TypeScript SDKs. |
| **`v0.3`** | Mid–Late Dec 2026 *(alongside LongMemOS `v2.2 GA`)* | Strictly backward-compatible additive extension adding opt-in (default-off) L2 read-only audit/evidence primitives and a 13-tool MCP contract. **100% backward-compatible** with `v0.2.x` core data-plane tools. |
| **`v1.0 GA`** | Jan 2027 | Formal specification freeze following initial production deployments and third-party blind evaluation feedback. |

### 2. SemVer 2.0 & Deprecation Policy (Post-`v1.0`)

Once `v1.0 GA` is frozen:
- **Zero Breaking Changes in `1.x`:** Within the same major version (`1.x`), changes are strictly restricted to backward-compatible additive fields and optional capabilities.
- **Advance Deprecation Window:** Any deprecated field or capability will be announced at least **2 minor versions (or >= 6 months)** ahead of removal, with a full compatibility transition period.

### 3. Reference Adapter & Dual Verification Drills (Planned Jan 2027)

To verify protocol neutrality without overclaiming before tests are public, we separate two distinct verification goals and plan to publish a minimal open-source **Reference Forwarding Adapter** (`<= 200` lines, standard SQLite FTS5, explicitly marked non-production, zero code/algorithm reuse from any commercial binary) alongside `v1.0 GA`:
- **Drill A (Swap Reader LLM / Agent Runtime):** Verify that changing the downstream Reader model or agent runtime requires zero re-indexing while keeping stored source text, version chains, and scope boundaries verifiable.
- **Drill B (Backend Offboarding / Exit Verification):** Verify structured handoff of transferable records (raw immutable events, human `supersede`/`deprecate` revisions, and audit trails) onto a non-commercial reference adapter while explicitly documenting non-transferable internal indexes/caches and reconstruction differences.

### 4. Architectural Boundary: Interface Portability vs. Anti-Exfiltration

UAMP separates **application-layer interface portability** from **bulk data exfiltration**:
- **Decoupled Application Interfaces:** Agents and business workflows integrate with standard UAMP / HTTP REST / MCP contracts rather than vendor-private SDKs.
- **Security-First Offboarding Boundary:** Regulated commercial backends (such as LongMemOS) intentionally omit casual bulk plaintext HTTP dump APIs to mitigate credential-compromise exfiltration. Swapping Reader models/runtimes and offboarding from a specific memory engine are treated as separate acceptance criteria; until Drill B and a structured offline encrypted handoff workflow are completed and publicly documented, UAMP does not claim frictionless lossless migration across commercial engines.

---

## Reference Benchmarks, Pinned Releases & Documentation

- **arXiv Technical Preprint (`cs.AI`):** <https://arxiv.org/abs/2612.04831> ([PDF](https://arxiv.org/pdf/2612.04831) · DOI: <https://doi.org/10.48550/arXiv.2612.04831>)
- **Website (Independent Dual Main-Sites):** <https://longmemos.com> ([JA](https://longmemos.com/ja)) | ZeroOS Control Plane: <https://zeroosai.com> ([JA](https://zeroosai.com/ja))
- **Pinned UAMP v0.2.0 Release:** <https://github.com/LongmemOS/uamp-spec/releases/tag/v0.2.0>
- **5-Benchmark / 10,957-Question First-Party Public Audit Kit (Pinned Release `v2.0.5-audit-20261127`):** [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) ([Release Tag](https://github.com/LongmemOS/longmemos-benchmarks/releases/tag/v2.0.5-audit-20261127))
- **Scenario-Routed Architecture Guides:** [UTF-8 Byte-Offset & SHA-256 Provenance (JA)](https://longmemos.com/ja/byte-offset-sha256-evidence-chain-onprem-llm-memory-20261202) | [LoCoMo Cat 5 Abstention & LongMemEval-M Audit (EN)](https://longmemos.com/adversarial-abstention-byte-span-provenance-agentic-memory-os-20261202)
- **Release Notes (EN / JA):** [`RELEASE_NOTES_v0.2.0.md`](./RELEASE_NOTES_v0.2.0.md)
- **72-Hour Walkthrough Guide (EN / 日本語 / 中文):** [`docs/EVAL_72H_GUIDE.md`](./docs/EVAL_72H_GUIDE.md) | [`docs/EVAL_72H_GUIDE.ja.md`](./docs/EVAL_72H_GUIDE.ja.md) | [`docs/EVAL_72H_GUIDE.zh-CN.md`](./docs/EVAL_72H_GUIDE.zh-CN.md)
- **72-Hour Black-Box Blind Evaluation Gateway:** The core retrieval engine (`LongMemOS Core`, SHA-256: `6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`) is commercial closed-source software (no source-level reproducible build or raw binary direct download is provided). Third-party evaluators, academic reviewers, and enterprise teams may run private blind test sets through our 72-hour isolated **UAMP v0.2.0** sandbox gateway (or schedule an NDA air-gapped on-site blind evaluation) — see [`VERIFICATION_REQUEST.md`](https://github.com/LongmemOS/longmemos-benchmarks/blob/main/VERIFICATION_REQUEST.md) | [`VERIFICATION_REQUEST.ja.md`](https://github.com/LongmemOS/longmemos-benchmarks/blob/main/VERIFICATION_REQUEST.ja.md).
- **Evaluation Key & Protocol Inquiries:** `eval@longmemos.com` (or <https://longmemos.com/#inquiryForm> / <https://longmemos.com/ja#inquiryForm>)

> **Proprietary Commercial Software & Verification Boundary**
> - **Closed-Source Core**: LongMemOS Core (`mb-server`) is proprietary commercial software. Only the UAMP protocol/thin SDKs (`uamp-spec`) and the first-party public audit kit (`longmemos-benchmarks`) are published publicly. We do **not** publish core source code, reproducible builds, bare downloadable binaries, or proprietary runtime internals (including internal retrieval pagination, candidate-budget windows, and context-packing parameters).
> - **Write vs. Read Scope**: Our zero-LLM / zero-learned-embedding / zero-network claim applies strictly to the deterministic write and local indexing path. Downstream Reader LLM inference, optional asynchronous consolidation, and host infrastructure are separate from the deterministic write path.
> - **Independent Verification Path**: [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) is a verifiable **first-party public audit kit** (not a third-party audit), and both [`arXiv:2612.04831`](https://arxiv.org/abs/2612.04831) (`https://doi.org/10.48550/arXiv.2612.04831`) and the linked Zenodo DOI (`10.5281/zenodo.24623205`) are technical preprints (not peer-reviewed). Third-party evaluators, benchmark maintainers, or enterprise teams wishing to independently measure end-to-end token usage, latency, memory footprint, and blind-set recall may request access to our **72-hour isolated black-box gateway** (`eval@longmemos.com`, via `uamp-spec v0.2.0`) or schedule an NDA air-gapped live evaluation.

## Citation

```bibtex
@misc{wang2026longmemos,
      title={LongMemOS: Zero-LLM-Write Deterministic Long-Term Memory for Enterprise AI Agents},
      author={Yi Wang},
      year={2026},
      eprint={2612.04831},
      archivePrefix={arXiv},
      primaryClass={cs.AI},
      doi={10.48550/arXiv.2612.04831},
      url={https://arxiv.org/abs/2612.04831}
}

@misc{wang2026longmemos_report,
  author    = {Wang, Yi},
  title     = {{LongMemOS: Zero-LLM-Write Deterministic Long-Term Memory for Enterprise AI Agents}},
  year      = {2026},
  month     = nov,
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.24623205},
  url       = {https://doi.org/10.5281/zenodo.24623205}
}
```

## License

Apache License 2.0 ([`LICENSE`](./LICENSE)).
