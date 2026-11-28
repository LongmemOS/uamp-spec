import { createHash, randomUUID } from "node:crypto";
import { BoundedRetryQueue, UampError } from "./queue.js";
import type {
  AuthorizedScopesResponse,
  ConsistencyMode,
  FlushReport,
  HealthResponse,
  IngestOptions,
  IngestRequest,
  IngestResponse,
  RecallRequest,
  RecallResponse,
  UampClientOptions,
  VerifyRequest,
  VerifyResponse,
} from "./types.js";

export function generateIdempotencyKey(
  writeScope: string,
  rawPayload: string,
  actorId?: string,
  nonce?: string
): string {
  const effectiveNonce = nonce ?? randomUUID();
  return createHash("sha256")
    .update(`${writeScope}\0${actorId ?? ""}\0${rawPayload}\0${effectiveNonce}`)
    .digest("hex");
}

function isTransientStatus(status: number): boolean {
  return status === 429 || (status >= 500 && status <= 599);
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export class UampClient {
  readonly baseUrl: string;
  readonly token: string;
  readonly runtime: string;
  readonly consistency: ConsistencyMode;
  readonly timeoutMs: number;
  readonly maxRetries: number;
  readonly retryBaseDelayMs: number;
  readonly retryQueue?: BoundedRetryQueue;
  private readonly fetchImpl: typeof fetch;

  constructor(options: UampClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.token = options.token ?? "";
    this.runtime = options.runtime ?? "custom";
    this.consistency = options.consistency ?? "strong";
    this.timeoutMs = options.timeoutMs ?? 10_000;
    this.maxRetries = Math.max(0, options.maxRetries ?? 0);
    this.retryBaseDelayMs = Math.max(1, options.retryBaseDelayMs ?? 50);
    this.retryQueue = options.retryQueue as BoundedRetryQueue | undefined;
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch;
  }

  private async requestJson<T>(
    method: string,
    path: string,
    opts: {
      body?: unknown;
      idempotencyKey?: string;
      consistency?: ConsistencyMode;
    } = {}
  ): Promise<T> {
    const headers: Record<string, string> = {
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
        let problem: Record<string, unknown> | undefined;
        let errorCode = `HTTP_${resp.status}`;
        let detail = text;
        try {
          const parsed = JSON.parse(text) as Record<string, unknown>;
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

      return (text ? JSON.parse(text) : {}) as T;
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

  health(): Promise<HealthResponse> {
    return this.requestJson<HealthResponse>("GET", "/v2/health");
  }

  listScopes(): Promise<AuthorizedScopesResponse> {
    return this.requestJson<AuthorizedScopesResponse>("GET", "/v2/memories/scopes");
  }

  async ingest(request: IngestRequest, options: IngestOptions = {}): Promise<IngestResponse> {
    const payload: IngestRequest = {
      ...request,
      source_runtime: request.source_runtime ?? this.runtime,
    };
    const effKey =
      options.idempotencyKey ??
      generateIdempotencyKey(payload.write_scope, payload.raw_payload, payload.actor_id);
    const effConsistency = options.consistency ?? this.consistency;
    const queueOnFailure = options.queueOnTransientFailure ?? true;

    let lastErr: UampError | undefined;
    for (let attempt = 0; attempt <= this.maxRetries; attempt++) {
      try {
        return await this.requestJson<IngestResponse>("POST", "/v2/memories/ingest", {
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

  recall(request: RecallRequest): Promise<RecallResponse> {
    return this.requestJson<RecallResponse>("POST", "/v2/memories/recall", { body: request });
  }

  verify(request: VerifyRequest): Promise<VerifyResponse> {
    return this.requestJson<VerifyResponse>("POST", "/v2/memories/verify", { body: request });
  }

  async flushRetryQueue(options: { force?: boolean } = {}): Promise<FlushReport> {
    if (!this.retryQueue) {
      return { succeeded: 0, rescheduled: 0, dropped: 0, remaining: 0 };
    }
    return this.retryQueue.flush(
      (item) =>
        this.requestJson<IngestResponse>("POST", "/v2/memories/ingest", {
          body: item.payload,
          idempotencyKey: item.idempotencyKey,
          consistency: item.consistency,
        }),
      options
    );
  }
}
