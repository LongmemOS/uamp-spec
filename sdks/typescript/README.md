# LongMemOS UAMP v0.2 TypeScript / JavaScript SDK (`@longmemos/uamp-client`)

The Node.js client uses native fetch and crypto and includes TypeScript declarations. This SDK targets the earlier HTTP subset. See the [current contract](../../spec/openapi.uamp-v1.0.yaml) for the full field set.

## Features

- Native `fetch` HTTP client supporting ESM (`import`), CommonJS (`require`), and full TypeScript declarations (`src/index.d.ts`)
- Scoped authentication via the Authorization header
- Automatic SHA-256 `Idempotency-Key` generation on `ingest`
- `X-LMOS-Consistency` (`strong` | `eventual`) and `X-LMOS-Runtime` headers
- Structured RFC 7807 `ProblemDetails` parsed into `UampError`
- `BoundedRetryQueue` ring buffer (max 1000 items by default) with exponential backoff

## UAMP 1.0 response compatibility

ES modules and CommonJS return the original response fields. Both sets of TypeScript declarations allow `classification`, `superseded_by` and the health field `embedded_models` to be omitted or null. Check for null and undefined before using these fields. An explicit `false` remains distinct from a missing health field.

A missing classification conveys no authorization. Use server grants and your policy for handling unclassified data.

## Quick Start

Use a disposable store. The example writes one record, recalls it and verifies the matching UTF-8 range. It uses the default scope of the [1.0 reference service](../../reference_shell/uamp_reference_server.py). For another service, select an authorized scope. Set `UAMP_ORIGIN` and provide `UAMP_TOKEN` to both processes through the environment. Use TLS outside loopback and keep credentials and excerpts out of logs.

```js
import { UampClient, BoundedRetryQueue } from "@longmemos/uamp-client";

const { UAMP_ORIGIN: origin, UAMP_TOKEN: token } = process.env;
if (!origin || !token) throw new Error("Set UAMP_ORIGIN and UAMP_TOKEN first");

const scope = "org:acme/dept:ops";
const queue = new BoundedRetryQueue({ maxSize: 1000 });
const client = new UampClient({
  baseUrl: origin,
  token,
  runtime: "custom",
  consistency: "strong",
  retryQueue: queue,
});

const receipt = await client.ingest({
  write_scope: scope,
  raw_payload: "Release freeze starts Friday 18:00 UTC.",
  classification: "internal",
});
console.log(receipt.event_id, receipt.logical_seq);

const recalled = await client.recall({
  query: "release freeze",
  read_scopes: [scope],
  top_k: 5,
});
const hit = recalled.items.find((item) => item.event_id === receipt.event_id);
if (!hit) throw new Error("Expected the new record in recall");
const proof = await client.verify({
  event_id: hit.event_id,
  expected_sha256: hit.sha256_digest,
  utf8_byte_span: hit.utf8_byte_span,
});
if (!proof.verified || proof.scope_uri !== scope || proof.raw_span_text !== hit.excerpt) {
  throw new Error("Evidence mismatch");
}
console.log(hit.event_id, proof.recomputed_sha256);
```

## Running Tests

Run from this directory in a repository checkout using Node.js 20+. The integration tests use Python 3.11+ with SQLite FTS5 to run the reference service on temporary loopback ports. Set `UAMP_TEST_PYTHON` to its executable if needed. The SDK itself does not use Python. With TypeScript and Node declarations available, run `tsc --noEmit` here to check both declaration sets against `test/response-types.ts`.

```bash
node --test test/client.test.mjs
```
