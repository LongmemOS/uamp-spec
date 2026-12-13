# LongMemOS UAMP v0.2 Python SDK (`longmemos-uamp-client`)

The synchronous and asynchronous Python clients use the standard library. This SDK targets the earlier HTTP subset. See the [current contract](../../spec/openapi.uamp-v1.0.yaml) for the full field set.

## Features

- Full UAMP v0.2 endpoints: `/v2/health`, `/v2/memories/ingest`, `/v2/memories/recall`, `/v2/memories/verify`, `/v2/memories/scopes`
- Scoped authentication via the Authorization header
- Automatic deterministic SHA-256 `Idempotency-Key` generation on ingest
- Explicit `X-LMOS-Consistency` (`strong` | `eventual`) and `X-LMOS-Runtime` headers
- Structured RFC 7807 `ProblemDetails` parsing into `UampError`
- Bounded ring-buffer `BoundedRetryQueue` (max 1000 items by default) with exponential backoff and optional JSONL disk persistence

## Quick Start

Use a compatible 0.2 gateway for this example. The Python decoder requires `classification` on every recall item. The [1.0 reference service](../../reference_shell/uamp_reference_server.py) omits that field, so decoding its nonempty results raises `KeyError`. For a local 1.0 check use the [HTTP test suite](../../conformance/uamp_v10_conformance.py).
Use a disposable scope. Set `UAMP_ORIGIN` to the service origin and inject a short-lived `UAMP_TOKEN` through the process environment. Use TLS outside loopback. The example writes one record. Keep credentials and excerpts out of logs.


```python
import os
from uamp_client import UampClient, IngestRequest, RecallRequest, BoundedRetryQueue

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
        write_scope="org:acme/dept:engineering",
        raw_payload="Release freeze starts Friday 18:00 UTC.",
        classification="internal",
    )
)
print(receipt.event_id, receipt.logical_seq)

recalled = client.recall(
    RecallRequest(
        query="release freeze",
        read_scopes=["org:acme/dept:engineering"],
        top_k=5,
    )
)
for item in recalled.items:
    print(item.event_id, item.sha256_digest)
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```
