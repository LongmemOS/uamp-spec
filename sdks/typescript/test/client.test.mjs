import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { createHash, randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import { lookup } from "node:dns/promises";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { fileURLToPath, format } from "node:url";
import { createRequire } from "node:module";
import { BoundedRetryQueue, UampClient, UampError, generateIdempotencyKey } from "../src/index.mjs";

const require = createRequire(import.meta.url);
const cjsSdk = require("../src/index.cjs");

function createMockServer() {
  const state = {
    token: randomUUID(),
    failIngest: false,
    events: new Map(),
    idempotency: new Map(),
    requests: [],
  };

  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      const rawBody = Buffer.concat(chunks).toString("utf8");
      const payload = rawBody ? JSON.parse(rawBody) : {};
      state.requests.push({
        method: req.method,
        url: req.url,
        headers: req.headers,
        body: payload,
      });

      const sendJson = (status, obj, ct = "application/json") => {
        const bodyStr = JSON.stringify(obj);
        res.writeHead(status, {
          "Content-Type": ct,
          "Content-Length": Buffer.byteLength(bodyStr),
        });
        res.end(bodyStr);
      };

      if (req.method === "GET" && req.url === "/v2/health") {
        return sendJson(200, {
          status: "healthy",
          service: "uamp-server",
          version: "2.1.0",
          embedded_models: false,
          license_state: "active",
        });
      }

      if (req.headers.authorization !== `Bearer ${state.token}`) {
        return sendJson(
          401,
          {
            type: "about:blank",
            title: "Unauthorized",
            status: 401,
            detail: "missing or invalid bearer token",
            error_code: "AUTH_INVALID_TOKEN",
          },
          "application/problem+json"
        );
      }

      if (req.method === "GET" && req.url === "/v2/memories/scopes") {
        return sendJson(200, {
          actor_id: "ts-sdk-user",
          read_scopes: ["org:acme/dept:eng"],
          write_scopes: ["org:acme/dept:eng"],
          max_classification: "confidential",
        });
      }

      if (req.method === "POST" && req.url === "/v2/memories/ingest") {
        if (state.failIngest) {
          return sendJson(
            503,
            {
              type: "about:blank",
              title: "Service Unavailable",
              status: 503,
              detail: "transient outage",
              error_code: "RATE_LIMIT_EXCEEDED",
            },
            "application/problem+json"
          );
        }
        if (payload.write_scope === "org:denied") {
          return sendJson(
            403,
            {
              type: "about:blank",
              title: "Forbidden",
              status: 403,
              detail: "write scope denied",
              error_code: "AUTH_SCOPE_FORBIDDEN",
            },
            "application/problem+json"
          );
        }

        const idemKey = req.headers["idempotency-key"] ?? "";
        if (idemKey && state.idempotency.has(idemKey)) {
          return sendJson(200, {
            ...state.idempotency.get(idemKey),
            idempotency_replayed: true,
          });
        }

        const seq = state.events.size + 1;
        const eventId = `ev_${seq}`;
        const text = String(payload.raw_payload);
        const sha = createHash("sha256").update(text, "utf8").digest("hex");
        const receipt = {
          event_id: eventId,
          logical_seq: seq,
          write_scope: payload.write_scope,
          payload_sha256: sha,
          utf8_byte_len: Buffer.byteLength(text, "utf8"),
          committed_at: "2026-11-28T00:00:00Z",
          idempotency_replayed: false,
        };
        state.events.set(eventId, {
          scope: payload.write_scope,
          text,
          sha256: sha,
        });
        if (idemKey) {
          state.idempotency.set(idemKey, receipt);
        }
        return sendJson(201, receipt);
      }

      if (req.method === "POST" && req.url === "/v2/memories/recall") {
        const q = String(payload.query ?? "").toLowerCase();
        const items = [];
        for (const [eventId, ev] of state.events.entries()) {
          if (ev.text.toLowerCase().includes(q)) {
            items.push({
              event_id: eventId,
              source_scope: ev.scope,
              classification: "internal",
              version_state: "active",
              superseded_by: null,
              effective_at: "2026-11-28T00:00:00Z",
              utf8_byte_span: [0, Buffer.byteLength(ev.text, "utf8")],
              excerpt: ev.text,
              sha256_digest: ev.sha256,
            });
          }
        }
        return sendJson(200, {
          items,
          server_logical_seq: state.events.size,
          recall_latency_ms: 0.8,
        });
      }

      if (req.method === "POST" && req.url === "/v2/memories/verify") {
        const ev = state.events.get(payload.event_id);
        if (!ev) {
          return sendJson(
            404,
            {
              type: "about:blank",
              title: "Not Found",
              status: 404,
              detail: "event not found",
              error_code: "AUDIT_SHA256_MISMATCH",
            },
            "application/problem+json"
          );
        }
        return sendJson(200, {
          verified: ev.sha256 === payload.expected_sha256,
          recomputed_sha256: ev.sha256,
          raw_span_text: ev.text,
          scope_uri: ev.scope,
        });
      }

      return sendJson(404, { error: "not found" });
    });
  });

  return { server, state };
}

async function withMockServer(fn) {
  const { server, state } = createMockServer();
  await new Promise((resolve) => server.listen(0, "localhost", resolve));
  try {
    const { address, port } = server.address();
    const baseUrl = format({ protocol: "http", hostname: address, port });
    await fn(baseUrl, state);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

test("ESM client executes health, scopes, ingest, recall, and verify with headers", async () => {
  await withMockServer(async (baseUrl, state) => {
    const client = new UampClient({
      baseUrl,
      token: state.token,
      runtime: "lmos-proxy",
      consistency: "strong",
    });

    const health = await client.health();
    assert.equal(health.status, "healthy");
    assert.equal(health.embedded_models, false);

    const scopes = await client.listScopes();
    assert.equal(scopes.actor_id, "ts-sdk-user");
    assert.deepEqual(scopes.write_scopes, ["org:acme/dept:eng"]);

    const receipt = await client.ingest({
      write_scope: "org:acme/dept:eng",
      raw_payload: "Release freeze starts Friday.",
      classification: "internal",
    });
    assert.equal(receipt.event_id, "ev_1");
    assert.equal(receipt.idempotency_replayed, false);

    const ingestReq = state.requests.find((r) => r.url === "/v2/memories/ingest");
    assert.equal(ingestReq.headers["x-lmos-consistency"], "strong");
    assert.equal(ingestReq.headers["x-lmos-runtime"], "lmos-proxy");
    assert.equal(ingestReq.headers["idempotency-key"].length, 64);

    const recalled = await client.recall({
      query: "Friday",
      read_scopes: ["org:acme/dept:eng"],
      top_k: 5,
    });
    assert.equal(recalled.items.length, 1);
    assert.equal(recalled.items[0].classification, "internal");
    assert.equal(recalled.items[0].excerpt, "Release freeze starts Friday.");

    const verified = await client.verify({
      event_id: receipt.event_id,
      expected_sha256: receipt.payload_sha256,
    });
    assert.equal(verified.verified, true);
    assert.equal(verified.raw_span_text, "Release freeze starts Friday.");
  });
});

test("BoundedRetryQueue handles transient outages, exponential backoff, and ring eviction", async () => {
  await withMockServer(async (baseUrl, state) => {
    const queue = new BoundedRetryQueue({ maxSize: 3, baseDelayMs: 5, maxDelayMs: 50 });
    const client = new UampClient({
      baseUrl,
      token: state.token,
      retryQueue: queue,
    });

    await assert.rejects(
      () => client.ingest({ write_scope: "org:denied", raw_payload: "forbidden" }),
      (err) => err instanceof UampError && err.status === 403 && err.errorCode === "AUTH_SCOPE_FORBIDDEN" && !err.queued
    );
    assert.equal(queue.size, 0);

    state.failIngest = true;
    await assert.rejects(
      () =>
        client.ingest(
          { write_scope: "org:acme/dept:eng", raw_payload: "queued payload" },
          { idempotencyKey: "ts-fixed-key-1" }
        ),
      (err) => err instanceof UampError && err.transient && err.queued
    );
    assert.equal(queue.size, 1);

    // Exponential backoff check while still failing.
    const reportFail = await client.flushRetryQueue({ force: true });
    assert.equal(reportFail.rescheduled, 1);
    assert.equal(queue.items()[0].attempts, 2);
    assert.equal(queue.computeBackoffMs(1), 5);
    assert.equal(queue.computeBackoffMs(2), 10);

    // Recover and flush.
    state.failIngest = false;
    const reportOk = await client.flushRetryQueue({ force: true });
    assert.equal(reportOk.succeeded, 1);
    assert.equal(reportOk.remaining, 0);

    // Ring buffer eviction at maxSize=3.
    for (let i = 0; i < 5; i += 1) {
      queue.enqueue(`ring-${i}`, { write_scope: "org:acme", raw_payload: String(i) });
    }
    assert.equal(queue.size, 3);
    assert.deepEqual(
      queue.items().map((x) => x.idempotencyKey),
      ["ring-2", "ring-3", "ring-4"]
    );
  });
});

test("CommonJS entrypoint and deterministic key generation work directly in Node", async () => {
  const k1 = generateIdempotencyKey("org:acme", "hello", "u1", "n1");
  const k2 = cjsSdk.generateIdempotencyKey("org:acme", "hello", "u1", "n1");
  assert.equal(k1, k2);
  assert.equal(k1.length, 64);

  await withMockServer(async (baseUrl, state) => {
    const client = new cjsSdk.UampClient({
      baseUrl,
      token: state.token,
    });
    const scopes = await client.listScopes();
    assert.equal(scopes.actor_id, "ts-sdk-user");
  });
});

for (const [kind, Client] of [["ESM", UampClient], ["CommonJS", cjsSdk.UampClient]]) {
  test(`${kind} calls UAMP 1.0 ingest, nonempty recall and verify`, async () => {
    const script = fileURLToPath(new URL("../../../reference_shell/uamp_reference_server.py", import.meta.url));
    const python = process.env.UAMP_TEST_PYTHON || (process.platform === "win32" ? "python" : "python3");
    const token = randomUUID();
    const child = spawn(python, ["-B", script, "--port", "0"], {
      env: { ...process.env, UAMP_TOKEN: token, UAMP_PEER_TOKEN: "" },
      stdio: ["ignore", "pipe", "inherit"],
      windowsHide: true,
    });
    const closed = once(child, "close");
    const lines = createInterface({ input: child.stdout });
    try {
      const [line] = await Promise.race([
        once(lines, "line", { signal: AbortSignal.timeout(10000) }),
        closed.then(() => { throw new Error("Reference service stopped before startup"); }),
      ]);
      const port = Number(line);
      assert.ok(Number.isInteger(port) && port > 0 && port <= 65535);
      const { address } = await lookup("localhost", { family: 4 });
      assert.ok(address.startsWith("127."));
      const client = new Client({ baseUrl: format({ protocol: "http", hostname: address, port }), token });
      const scope = "org:acme/dept:ops";
      const text = "Quartz 海🌊";
      const hash = (value) => createHash("sha256").update(value, "utf8").digest("hex");
      const receipt = await client.ingest({ write_scope: scope, raw_payload: text });
      assert.equal(receipt.payload_sha256, hash(text));
      const { items } = await client.recall({ query: "Quartz", read_scopes: [scope] });
      assert.equal(items.length, 1);
      const [hit] = items;
      assert.equal(hit.event_id, receipt.event_id);
      assert.equal(hit.source_scope, scope);
      assert.equal(hit.classification, undefined);
      assert.equal(hit.excerpt, text);
      assert.equal(hit.sha256_digest, hash(text));
      assert.deepEqual(hit.utf8_byte_span, [0, Buffer.byteLength(text)]);
      const proof = await client.verify({
        event_id: hit.event_id,
        expected_sha256: hit.sha256_digest,
        utf8_byte_span: hit.utf8_byte_span,
      });
      assert.equal(proof.verified, true);
      assert.equal(proof.scope_uri, scope);
      assert.equal(proof.recomputed_sha256, hash(text));
      assert.equal(proof.raw_span_text, text);
      const start = Buffer.byteLength("Quartz ");
      const span = await client.verify({
        event_id: hit.event_id, expected_sha256: hash("海"), utf8_byte_span: [start, start + 3],
      });
      assert.equal(span.verified, true);
      assert.equal(span.raw_span_text, "海");
      const mismatch = await client.verify({ event_id: hit.event_id, expected_sha256: "0".repeat(64) });
      assert.equal(mismatch.verified, false);
      assert.equal((await client.health()).embedded_models, undefined);
    } finally {
      lines.close();
      child.kill();
      await closed;
    }
  });
}
