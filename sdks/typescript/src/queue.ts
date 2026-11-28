import type {
  BoundedRetryQueueLike,
  BoundedRetryQueueOptions,
  ConsistencyMode,
  FlushReport,
  IngestRequest,
  QueuedIngestItem,
} from "./types.js";

export class UampError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly problem?: Record<string, unknown>;
  readonly transient: boolean;
  queued: boolean;

  constructor(
    message: string,
    opts: {
      status?: number;
      errorCode?: string;
      problem?: Record<string, unknown>;
      transient?: boolean;
      queued?: boolean;
    } = {}
  ) {
    super(message);
    this.name = "UampError";
    this.status = opts.status ?? 0;
    this.errorCode = opts.errorCode ?? "TRANSPORT_ERROR";
    this.problem = opts.problem;
    this.transient = opts.transient ?? false;
    this.queued = opts.queued ?? false;
  }
}

export class BoundedRetryQueue implements BoundedRetryQueueLike {
  readonly maxSize: number;
  readonly baseDelayMs: number;
  readonly maxDelayMs: number;
  private buffer: QueuedIngestItem[] = [];

  constructor(options: BoundedRetryQueueOptions = {}) {
    const maxSize = options.maxSize ?? 1000;
    if (maxSize < 1) {
      throw new Error("maxSize must be >= 1");
    }
    this.maxSize = maxSize;
    this.baseDelayMs = Math.max(1, options.baseDelayMs ?? 100);
    this.maxDelayMs = Math.max(this.baseDelayMs, options.maxDelayMs ?? 30_000);
  }

  get size(): number {
    return this.buffer.length;
  }

  items(): QueuedIngestItem[] {
    return this.buffer.map((entry) => ({ ...entry }));
  }

  computeBackoffMs(attempts: number): number {
    const exp = Math.min(16, Math.max(0, attempts - 1));
    return Math.min(this.maxDelayMs, this.baseDelayMs * 2 ** exp);
  }

  enqueue(
    idempotencyKey: string,
    payload: IngestRequest,
    consistency: ConsistencyMode = "strong",
    nowMs: number = Date.now()
  ): QueuedIngestItem {
    const existing = this.buffer.find((item) => item.idempotencyKey === idempotencyKey);
    if (existing) {
      return existing;
    }
    if (this.buffer.length >= this.maxSize) {
      this.buffer.shift();
    }
    const entry: QueuedIngestItem = {
      idempotencyKey,
      payload: { ...payload },
      consistency,
      attempts: 1,
      nextRetryAtMs: nowMs + this.computeBackoffMs(1),
    };
    this.buffer.push(entry);
    return entry;
  }

  async flush(
    sender: (item: QueuedIngestItem) => Promise<unknown>,
    options: { force?: boolean; nowMs?: number } = {}
  ): Promise<FlushReport> {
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
