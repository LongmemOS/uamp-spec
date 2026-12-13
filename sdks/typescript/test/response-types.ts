// Compile both the public declarations and the source interfaces with strict null checks.
import type { HealthResponse, RecallItem } from "@longmemos/uamp-client";
import type { HealthResponse as SourceHealth, RecallItem as SourceItem } from "../src/types.js";

const minimal: RecallItem & SourceItem = {
  event_id: "example",
  source_scope: "org:acme/dept:ops",
  version_state: "active",
  effective_at: "2026-01-01T00:00:00Z",
  utf8_byte_span: [0, 0],
  excerpt: "",
  sha256_digest: "0".repeat(64),
};
const nullable: RecallItem & SourceItem = { ...minimal, classification: null, superseded_by: null };
const legacy: RecallItem & SourceItem = { ...minimal, classification: "internal", superseded_by: "next" };
const health: HealthResponse & SourceHealth = { status: "healthy", service: "UAMP", version: "1.0.0" };
const legacyHealth: HealthResponse & SourceHealth = { ...health, embedded_models: false };
