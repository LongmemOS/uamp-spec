# UAMP v0.2.0 Release Notes (English / 日本語)

**Release Tag**: `v0.2.0`  
**Contract Version**: OpenAPI 3.1.0 (`uamp-spec/openapi.yaml`)  
**SDK Compatibility**: Python 3.9+ (`longmemos-uamp-client`), Node.js 20+ / TypeScript (`@longmemos/uamp-client`)

---

## English Summary

### What's New in UAMP v0.2.0

1. **UAMP v0.2 Data Plane Contract (`uamp-spec/openapi.yaml`)**:
   - Standardized five data-plane endpoints: `/v2/health`, `/v2/memories/ingest`, `/v2/memories/recall`, `/v2/memories/verify`, and `/v2/memories/scopes`.
   - Strict **Write-Single / Read-Merge Scope URI** model (`org:<id>/dept:<dept>/...`) plus four classification levels (`public`, `internal`, `confidential`, `restricted`).
   - Standardized **RFC 7807 `application/problem+json`** errors with deterministic `error_code` identifiers.
2. **Idempotency & Strong Consistency Barrier**:
   - First-class `Idempotency-Key` support for safe retries (`201 Created` on first write, `200 OK` on identical replay, `409 Conflict` on mismatched payload).
   - `X-LMOS-Consistency: strong` WAL commit visibility barrier ensuring immediate read-after-write consistency across runtime adapters.
3. **Zero-Dependency Python & TypeScript Thin SDKs**:
   - Python (`UampClient`, `AsyncUampClient`) built purely on Python stdlib (`urllib.request`, `asyncio`, `hashlib`).
   - TypeScript / JavaScript (`@longmemos/uamp-client`) dual ESM + CommonJS package built purely on native `fetch` and `node:crypto`.
   - Deterministic `BoundedRetryQueue` (max 1000 buffered entries with exponential backoff) included in both SDKs.
4. **Standard MCP Adapter Metadata (`lmos-mcp`)**:
   - Exposes `memory_recall`, `memory_ingest`, `memory_verify_evidence`, and `memory_list_scopes` over `stdio` and HTTP/SSE (`GET /sse`, `POST /messages`, `POST /mcp`, `GET /health`).
5. **Cryptographic Provenance Verification**:
   - `/v2/memories/verify` recomputes live SHA-256 checksums over immutable stored UTF-8 text or byte spans.

---

## 日本語サマリー（リリースノート）

### UAMP v0.2.0 の主な新機能・改善点

1. **UAMP v0.2 データプレーン仕様 (`uamp-spec/openapi.yaml`)**:
   - `/v2/health`、`/v2/memories/ingest`、`/v2/memories/recall`、`/v2/memories/verify`、`/v2/memories/scopes` の 5 つの標準エンドポイントを OpenAPI 3.1.0 として確定。
   - **Write-Single / Read-Merge Scope URI** による厳格なテナント・部門分離と機密分類（`public` / `internal` / `confidential` / `restricted`）の上限チェックを導入。
   - すべてのエラー応答を **RFC 7807 (`application/problem+json`)** 形式および決定的な `error_code` に統一。
2. **冪等性キーと強一貫性（Strong Consistency）バリア**:
   - `Idempotency-Key` ヘッダーによる安全なリトライ重複排除（初回 `201`、同一再送 `200`、ペイロード不一致 `409`）。
   - `X-LMOS-Consistency: strong` による書き込み直後の可視性保証。
3. **外部依存ゼロの Python / TypeScript 薄型 SDK**:
   - Python SDK（同期 `UampClient`・非同期 `AsyncUampClient`）および TypeScript SDK（ESM / CJS 両対応）を標準ライブラリのみで提供。
   - オフライン耐性を高める有界リトライキュー `BoundedRetryQueue`（既定上限 1000 件・指数バックオフ）を標準搭載。
4. **MCP アダプター定義 (`lmos-mcp`)**:
   - `stdio` および HTTP/SSE トランスポートに対応し、`memory_recall`・`memory_ingest`・`memory_verify_evidence`・`memory_list_scopes` の 4 ツールを標準公開。
5. **リアルタイム改ざん検証**:
   - `/v2/memories/verify` により、保存済み UTF-8 原文およびバイトスパンに対するライブ SHA-256 再計算・証跡照合を実現。
