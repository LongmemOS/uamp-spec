# LongMemOS UAMP v0.2 Python SDK (`longmemos-uamp-client`)

Zero-dependency synchronous (`UampClient`) and asynchronous (`AsyncUampClient`) Python SDK built strictly on the Python standard library (`urllib.request`, `asyncio`, `hashlib`) and aligned with `uamp-spec/openapi.yaml`.

## Features

- Full UAMP v0.2 endpoints: `/v2/health`, `/v2/memories/ingest`, `/v2/memories/recall`, `/v2/memories/verify`, `/v2/memories/scopes`
- Scoped Bearer JWT / API Key authentication (`Authorization: Bearer <token>`)
- Automatic deterministic SHA-256 `Idempotency-Key` generation on ingest
- Explicit `X-LMOS-Consistency` (`strong` | `eventual`) and `X-LMOS-Runtime` headers
- Structured RFC 7807 `ProblemDetails` parsing into `UampError`
- Bounded ring-buffer `BoundedRetryQueue` (max 1000 items by default) with exponential backoff and optional JSONL disk persistence

## Quick Start

```python
from uamp_client import UampClient, IngestRequest, RecallRequest, BoundedRetryQueue

queue = BoundedRetryQueue(max_size=1000)
client = UampClient(
    base_url="http://127.0.0.1:8787",
    token="<YOUR_SCOPED_TOKEN>",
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
    print(item.event_id, item.excerpt)
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```
