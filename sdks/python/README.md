# LongMemOS UAMP v0.2 Python SDK (`longmemos-uamp-client`)

The synchronous and asynchronous Python clients use the standard library. This SDK targets the earlier HTTP subset. See the [current contract](../../spec/openapi.uamp-v1.0.yaml) for the full field set.

## Features

- Full UAMP v0.2 endpoints: `/v2/health`, `/v2/memories/ingest`, `/v2/memories/recall`, `/v2/memories/verify`, `/v2/memories/scopes`
- Scoped authentication via the Authorization header
- Automatic deterministic SHA-256 `Idempotency-Key` generation on ingest
- Explicit `X-LMOS-Consistency` (`strong` | `eventual`) and `X-LMOS-Runtime` headers
- Structured RFC 7807 `ProblemDetails` parsing into `UampError`
- Bounded ring-buffer `BoundedRetryQueue` (max 1000 items by default) with exponential backoff and optional JSONL disk persistence

## UAMP 1.0 response compatibility

Both Python clients preserve `classification` when a gateway supplies it. Missing or null classifications become `None`. The same rule applies to `superseded_by`. A missing `embedded_models` health field becomes `None`, distinct from an explicit `False`.

A missing classification conveys no authorization. Use server grants and your policy for handling unclassified data.

## Quick Start

Use a disposable store. The example writes one record, recalls it and verifies the matching UTF-8 range. It uses the default scope of the [1.0 reference service](../../reference_shell/uamp_reference_server.py). For another service, select an authorized scope. Set `UAMP_ORIGIN` and provide `UAMP_TOKEN` to both processes through the environment. Use TLS outside loopback and keep credentials and excerpts out of logs.

```python
import os
from uamp_client import UampClient, IngestRequest, RecallRequest, VerifyRequest, BoundedRetryQueue

scope = "org:acme/dept:ops"
queue = BoundedRetryQueue(max_size=1000)
client = UampClient(
    base_url=os.environ["UAMP_ORIGIN"],
    token=os.environ["UAMP_TOKEN"],
    runtime="custom",
    consistency="strong",
    retry_queue=queue,
)

receipt = client.ingest(
    IngestRequest(
        write_scope=scope,
        raw_payload="Release freeze starts Friday 18:00 UTC.",
        classification="internal",
    )
)
print(receipt.event_id, receipt.logical_seq)

recalled = client.recall(
    RecallRequest(
        query="release freeze",
        read_scopes=[scope],
        top_k=5,
    )
)
hit = next((item for item in recalled.items if item.event_id == receipt.event_id), None)
if hit is None:
    raise RuntimeError("Expected the new record in recall")
proof = client.verify(VerifyRequest(hit.event_id, hit.sha256_digest, hit.utf8_byte_span))
if not proof.verified or proof.scope_uri != scope or proof.raw_span_text != hit.excerpt:
    raise ValueError("Evidence mismatch")
print(hit.event_id, proof.recomputed_sha256)
```

## Running Tests

Run from this directory in a repository checkout using Python 3.11+ with SQLite FTS5. The integration tests start the reference service on a temporary loopback port for each client and stop it after the test.

```bash
python -m unittest discover -s tests -v
```
