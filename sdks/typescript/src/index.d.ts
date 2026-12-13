export type ClassificationLevel = "public" | "internal" | "confidential" | "restricted";
export type ConsistencyMode = "strong" | "eventual";
export type RuntimeAdapter = "lmos-proxy" | "lmos-mcp" | "zeroos" | "langgraph" | "custom";
export type EventKind = "user_turn" | "assistant_turn" | "approval" | "policy_update" | "system_event";

export type ErrorCode =
  | "AUTH_INVALID_TOKEN"
  | "AUTH_SCOPE_FORBIDDEN"
  | "AUTH_CLASSIFICATION_FORBIDDEN"
  | "IDEMPOTENCY_PAYLOAD_CONFLICT"
  | "LICENSE_MISSING_OR_INVALID_SIGNATURE"
  | "LICENSE_DOMAIN_MISMATCH"
  | "LICENSE_READ_ONLY_EXPORT"
  | "LICENSE_MAINTENANCE_EXPIRED"
  | "LICENSE_UPGRADE_NOT_AUTHORIZED"
  | "LICENSE_DOWNGRADE_FORBIDDEN"
  | "CONFIG_FORBIDDEN_KEY"
  | "FEATURE_NOT_IN_COMMUNITY_EDITION"
  | "AUDIT_SHA256_MISMATCH"
  | "RATE_LIMIT_EXCEEDED";

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  error_code: ErrorCode | string;
  instance?: string;
  [key: string]: unknown;
}

export interface HealthResponse {
  status: "healthy" | "read_only_export";
  service: string;
  version: string;
  embedded_models?: boolean | null;
  license_state?: "active" | "grace_warning" | "read_only_export" | "unlicensed_dev";
}

export interface IngestRequest {
  write_scope: string;
  raw_payload: string;
  classification?: ClassificationLevel;
  actor_id?: string;
  source_runtime?: string;
  event_kind?: EventKind;
  effective_at?: string;
  supersedes_event_id?: string;
  metadata?: Record<string, string | number | boolean | null>;
}

export interface IngestResponse {
  event_id: string;
  logical_seq: number;
  write_scope: string;
  payload_sha256: string;
  utf8_byte_len: number;
  committed_at: string;
  idempotency_replayed: boolean;
}

export interface RecallRequest {
  query: string;
  read_scopes?: string[];
  max_classification?: ClassificationLevel;
  top_k?: number;
  as_of?: string;
  include_superseded?: boolean;
}

export interface RecallItem {
  event_id: string;
  source_scope: string;
  classification?: ClassificationLevel | null;
  version_state: "active" | "superseded";
  superseded_by?: string | null;
  effective_at: string;
  utf8_byte_span: [number, number];
  excerpt: string;
  sha256_digest: string;
}

export interface RecallResponse {
  items: RecallItem[];
  server_logical_seq: number;
  recall_latency_ms: number;
}

export interface VerifyRequest {
  event_id: string;
  expected_sha256: string;
  utf8_byte_span?: [number, number];
}

export interface VerifyResponse {
  verified: boolean;
  recomputed_sha256: string;
  raw_span_text: string;
  scope_uri: string;
}

export interface AuthorizedScopesResponse {
  actor_id: string;
  read_scopes: string[];
  write_scopes: string[];
  max_classification: ClassificationLevel;
}

export interface QueuedIngestItem {
  idempotencyKey: string;
  payload: IngestRequest;
  consistency: ConsistencyMode;
  attempts: number;
  nextRetryAtMs: number;
}

export interface BoundedRetryQueueOptions {
  maxSize?: number;
  baseDelayMs?: number;
  maxDelayMs?: number;
}

export interface FlushReport {
  succeeded: number;
  rescheduled: number;
  dropped: number;
  remaining: number;
}

export interface IngestOptions {
  idempotencyKey?: string;
  consistency?: ConsistencyMode;
  queueOnTransientFailure?: boolean;
}

export interface UampClientOptions {
  baseUrl: string;
  token?: string;
  runtime?: RuntimeAdapter | string;
  consistency?: ConsistencyMode;
  timeoutMs?: number;
  maxRetries?: number;
  retryBaseDelayMs?: number;
  retryQueue?: BoundedRetryQueue;
  fetchImpl?: typeof fetch;
}

export declare function generateIdempotencyKey(
  writeScope: string,
  rawPayload: string,
  actorId?: string,
  nonce?: string
): string;

export declare class UampError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly problem?: Record<string, unknown>;
  readonly transient: boolean;
  queued: boolean;
  constructor(
    message: string,
    opts?: {
      status?: number;
      errorCode?: string;
      problem?: Record<string, unknown>;
      transient?: boolean;
      queued?: boolean;
    }
  );
}

export declare class BoundedRetryQueue {
  readonly maxSize: number;
  readonly baseDelayMs: number;
  readonly maxDelayMs: number;
  constructor(options?: BoundedRetryQueueOptions);
  get size(): number;
  items(): QueuedIngestItem[];
  computeBackoffMs(attempts: number): number;
  enqueue(
    idempotencyKey: string,
    payload: IngestRequest,
    consistency?: ConsistencyMode,
    nowMs?: number
  ): QueuedIngestItem;
  flush(
    sender: (item: QueuedIngestItem) => Promise<unknown>,
    options?: { force?: boolean; nowMs?: number }
  ): Promise<FlushReport>;
}

export declare class UampClient {
  readonly baseUrl: string;
  readonly token: string;
  readonly runtime: string;
  readonly consistency: ConsistencyMode;
  readonly timeoutMs: number;
  readonly maxRetries: number;
  readonly retryBaseDelayMs: number;
  readonly retryQueue?: BoundedRetryQueue;
  constructor(options: UampClientOptions);
  health(): Promise<HealthResponse>;
  listScopes(): Promise<AuthorizedScopesResponse>;
  ingest(request: IngestRequest, options?: IngestOptions): Promise<IngestResponse>;
  recall(request: RecallRequest): Promise<RecallResponse>;
  verify(request: VerifyRequest): Promise<VerifyResponse>;
  flushRetryQueue(options?: { force?: boolean }): Promise<FlushReport>;
}
