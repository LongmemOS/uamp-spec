# UAMP — Universal Auditable Memory Protocol (v0.1 Draft)

[![Spec Status](https://img.shields.io/badge/Spec-v0.1%20Draft-blue)](./openapi.yaml)
[![License](https://img.shields.io/badge/License-Apache--2.0-lightgrey)](./LICENSE)

**UAMP (Universal Auditable Memory Protocol)** is an open, model-agnostic HTTP/JSON protocol specification for **deterministic, cryptographically verifiable long-term memory** in AI Agents.

While MCP and A2A standardize tool invocation and agent-to-agent messaging, UAMP standardizes the **sovereign memory layer**: how any agent writes immutable raw events, resolves superseded state across long horizons, retrieves bounded evidence, and cryptographically verifies UTF-8 byte spans via SHA-256 receipts without vendor lock-in.

## Core Design Principles

1. **Model-Agnostic Sovereignty:** Memory lives independently of any LLM vendor or conversation window.
2. **Zero-Destructive-Summary Provenance:** Every recalled memory fact traces back to an immutable raw source event with exact UTF-8 byte offsets `[byte_start, byte_end)`.
3. **Cryptographic Verifiability:** Every evidence span carries a recomputable SHA-256 digest so regulated industries (finance, healthcare, manufacturing, government) can audit AI outputs deterministically.
4. **Deterministic Supersession:** Conflicting updates over time are linked via explicit `supersedes` chains rather than relying solely on fuzzy vector similarity.
5. **Strict Tenant & Namespace Isolation:** Hard namespace boundaries with ephemeral TTL purge support for zero-retention blind evaluations.

## Public Black-Box Evaluation Endpoints (v0.1)

See [`openapi.yaml`](./openapi.yaml) for the complete OpenAPI 3.1 contract:

| Method & Path | Purpose |
| :--- | :--- |
| `POST /uamp/v1/ingest` | Ingest raw conversation turns / events into an isolated tenant namespace (0-LLM deterministic persistence) |
| `POST /uamp/v1/recall` | Query active memory facts and bounded evidence spans with `supersedes` resolution |
| `POST /uamp/v1/verify` | Verify an evidence span's UTF-8 byte range and recompute its SHA-256 provenance receipt |
| `DELETE /uamp/v1/namespaces/{namespace}` | Purge an isolated tenant/evaluation namespace and destroy ephemeral state |

## Reference Benchmarks & Blind Verification

* **5-Benchmark / 10,957-Question Public Audit Kit:** [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks)
* **Request a 72-Hour Sandboxed UAMP Evaluation Key:** See [`VERIFICATION_REQUEST.md`](https://github.com/LongmemOS/longmemos-benchmarks/blob/main/VERIFICATION_REQUEST.md) or email `eval@longmemos.com`.

## License

Apache License 2.0.
