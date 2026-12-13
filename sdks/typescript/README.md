# LongMemOS UAMP v0.2 TypeScript / JavaScript SDK (`@longmemos/uamp-client`)

The Node.js client uses native fetch and crypto and includes TypeScript declarations. This SDK targets the earlier HTTP subset. See the [current contract](../../spec/openapi.uamp-v1.0.yaml) for the full field set.

## Features

- Native `fetch` HTTP client supporting ESM (`import`), CommonJS (`require`), and full TypeScript declarations (`src/index.d.ts`)
- Scoped authentication via the Authorization header
- Automatic SHA-256 `Idempotency-Key` generation on `ingest`
- `X-LMOS-Consistency` (`strong` | `eventual`) and `X-LMOS-Runtime` headers
- Structured RFC 7807 `ProblemDetails` parsed into `UampError`
- `BoundedRetryQueue` ring buffer (max 1000 items by default) with exponential backoff

## Quick Start
Use a disposable scope. Set `UAMP_ORIGIN` to the service origin and inject a short-lived `UAMP_TOKEN` through the process environment. Use TLS outside loopback. The example writes one record. Keep credentials and excerpts out of logs.


```js
import { UampClient, BoundedRetryQueue } from "@longmemos/uamp-client";

const { UAMP_ORIGIN: origin, UAMP_TOKEN: token } = process.env;
if (!origin || !token) throw new Error("Set UAMP_ORIGIN and UAMP_TOKEN first");

const queue = new BoundedRetryQueue({ maxSize: 1000 });
const client = new UampClient({
  baseUrl: origin,
  token,
  runtime: "custom",
  consistency: "strong",
  retryQueue: queue,
});

const receipt = await client.ingest({
  write_scope: "org:acme/dept:engineering",
  raw_payload: "Release freeze starts Friday 18:00 UTC.",
  classification: "internal",
});
console.log(receipt.event_id, receipt.logical_seq);

const recalled = await client.recall({
  query: "release freeze",
  read_scopes: ["org:acme/dept:engineering"],
  top_k: 5,
});
console.log(recalled.items.map(({ event_id, sha256_digest }) => ({ event_id, sha256_digest })));
```

## Running Tests

```bash
node --test test/client.test.mjs
```
