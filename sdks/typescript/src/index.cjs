"use strict";

const { createHash, randomUUID } = require("node:crypto");

function generateIdempotencyKey(writeScope, rawPayload, actorId, nonce) {
  const effectiveNonce = nonce ?? randomUUID();
  return createHash("sha256")
    .update(`${writeScope}\0${actorId ?? ""}\0${rawPayload}\0${effectiveNonce}`)
    .digest("hex");
}

function isTransientStatus(status) {
  return status === 429 || (status >= 500 && status <= 599);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

class UampError extends Error {
  constructor(message, opts = {}) {
    super(message);
    this.name = "UampError";
    this.status = opts.status ?? 0;
    this.errorCode = opts.errorCode ?? "TRANSPORT_ERROR";
    this.problem = opts.problem;
    this.transient = opts.transient ?? false;
    this.queued = opts.queued ?? false;
  }
}

class BoundedRetryQueue {
  constructor(options = {}) {
    const maxSize = options.maxSize ?? 1000;
    if (maxSize < 1) {
      throw new Error("maxSize must be >= 1");
    }
    this.maxSize = maxSize;
    this.baseDelayMs = Math.max(1, options.baseDelayMs ?? 100);
    this.maxDelayMs = Math.max(this.baseDelayMs, options.maxDelayMs ?? 30_000);
    this.buffer = [];
  }

  get size() {
    return this.buffer.length;
  }

  items() {
    return this.buffer.map((entry) => ({ ...entry }));
  }

  computeBackoffMs(attempts) {
    const exp = Math.min(16, Math.max(0, attempts - 1));
    return Math.min(this.maxDelayMs, this.baseDelayMs * 2 ** exp);
  }

  enqueue(idempotencyKey, payload, consistency = "strong", nowMs = Date.now()) {
    const existing = this.buffer.find((item) => item.idempotencyKey === idempotencyKey);
    if (existing) {
      return existing;
    }
    if (this.buffer.length >= this.maxSize) {
      this.buffer.shift();
    }
    const entry = {
      idempotencyKey,
      payload: { ...payload },
      consistency,
      attempts: 1,
      nextRetryAtMs: nowMs + this.computeBackoffMs(1),
    };
    this.buffer.push(entry);
    return entry;
  }

  async flush(sender, options = {}) {
    const force = options.force ?? false;
    const now = options.nowMs ?? Date.now();
    const snapshot = [...this.buffer];

    let succeeded = 0;
    let rescheduled = 0;
    let dropped = 0;

    for (const item of snapshot) {
      if (!force && item.nextRetryAtMs > now) {
        continue;
      }
      try {
        await sender(item);
        this.buffer = this.buffer.filter((it) => it.idempotencyKey !== item.idempotencyKey);
        succeeded += 1;
      } catch (err) {
        if (err instanceof UampError && !err.transient) {
          this.buffer = this.buffer.filter((it) => it.idempotencyKey !== item.idempotencyKey);
          dropped += 1;
        } else {
          const target = this.buffer.find((it) => it.idempotencyKey === item.idempotencyKey);
          if (target) {
            target.attempts += 1;
            target.nextRetryAtMs = now + this.computeBackoffMs(target.attempts);
          }
          rescheduled += 1;
        }
      }
    }

    return {
      succeeded,
      rescheduled,
      dropped,
      remaining: this.buffer.length,
    };
  }
}

class UampClient {
  constructor(options) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.token = options.token ?? "";
    this.runtime = options.runtime ?? "custom";
    this.consistency = options.consistency ?? "strong";
    this.timeoutMs = options.timeoutMs ?? 10_000;
    this.maxRetries = Math.max(0, options.maxRetries ?? 0);
    this.retryBaseDelayMs = Math.max(1, options.retryBaseDelayMs ?? 50);
    this.retryQueue = options.retryQueue;
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch;
  }

  async requestJson(method, path, opts = {}) {
    const headers = {
      Accept: "application/json",
      "X-LMOS-Runtime": this.runtime,
    };
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`;
    }
    if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (opts.consistency !== undefined) {
      headers["X-LMOS-Consistency"] = opts.consistency;
    }
    if (opts.idempotencyKey !== undefined) {
      headers["Idempotency-Key"] = opts.idempotencyKey;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);

    try {
      const resp = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers,
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
        signal: controller.signal,
      });

      const text = await resp.text();
      if (!resp.ok) {
        let problem;
        let errorCode = `HTTP_${resp.status}`;
        let detail = text;
        try {
          const parsed = JSON.parse(text);
          if (parsed && typeof parsed === "object" && "error_code" in parsed) {
            problem = parsed;
            errorCode = String(parsed.error_code);
            detail = String(parsed.detail ?? parsed.title ?? text);
          }
        } catch {
          // non-JSON error payload
        }
        throw new UampError(`UAMP ${method} ${path} failed (${resp.status} ${errorCode}): ${detail}`, {
          status: resp.status,
          errorCode,
          problem,
          transient: isTransientStatus(resp.status),
        });
      }

      return text ? JSON.parse(text) : {};
    } catch (err) {
      if (err instanceof UampError) {
        throw err;
      }
      throw new UampError(`UAMP ${method} ${path} transport error: ${String(err)}`, {
        status: 0,
        errorCode: "TRANSPORT_ERROR",
        transient: true,
      });
    } finally {
      clearTimeout(timer);
    }
  }

  health() {
    return this.requestJson("GET", "/v2/health");
  }

  listScopes() {
    return this.requestJson("GET", "/v2/memories/scopes");
  }

  async ingest(request, options = {}) {
    const payload = {
      ...request,
      source_runtime: request.source_runtime ?? this.runtime,
    };
    const effKey =
      options.idempotencyKey ??
      generateIdempotencyKey(payload.write_scope, payload.raw_payload, payload.actor_id);
    const effConsistency = options.consistency ?? this.consistency;
    const queueOnFailure = options.queueOnTransientFailure ?? true;

    let lastErr;
    for (let attempt = 0; attempt <= this.maxRetries; attempt++) {
      try {
        return await this.requestJson("POST", "/v2/memories/ingest", {
          body: payload,
          idempotencyKey: effKey,
          consistency: effConsistency,
        });
      } catch (err) {
        if (!(err instanceof UampError)) {
          throw err;
        }
        lastErr = err;
        if (!err.transient || attempt >= this.maxRetries) {
          break;
        }
        await sleep(this.retryBaseDelayMs * 2 ** attempt);
      }
    }

    if (lastErr && lastErr.transient && queueOnFailure && this.retryQueue) {
      this.retryQueue.enqueue(effKey, payload, effConsistency);
      lastErr.queued = true;
    }
    throw lastErr;
  }

  recall(request) {
    return this.requestJson("POST", "/v2/memories/recall", { body: request });
  }

  verify(request) {
    return this.requestJson("POST", "/v2/memories/verify", { body: request });
  }

  async flushRetryQueue(options = {}) {
    if (!this.retryQueue) {
      return { succeeded: 0, rescheduled: 0, dropped: 0, remaining: 0 };
    }
    return this.retryQueue.flush(
      (item) =>
        this.requestJson("POST", "/v2/memories/ingest", {
          body: item.payload,
          idempotencyKey: item.idempotencyKey,
          consistency: item.consistency,
        }),
      options
    );
  }
}

module.exports = {
  UampClient,
  UampError,
  BoundedRetryQueue,
  generateIdempotencyKey,
};
