# lmos-mcp — LongMemOS UAMP v0.2 MCP Adapter

`lmos-mcp` is a lightweight Model Context Protocol (MCP) JSON-RPC 2.0 adapter that connects any MCP-compatible host runtime to a LongMemOS UAMP v0.2 data-plane endpoint (`/v2/memories/*`) over `stdio` or HTTP/SSE.

## Exposed Tools

| Tool Name | UAMP Endpoint | Description |
| :--- | :--- | :--- |
| `memory_recall` | `POST /v2/memories/recall` | Retrieve grounded memory items filtered by authorized `read_scopes` and classification ceiling. |
| `memory_ingest` | `POST /v2/memories/ingest` | Persist immutable UTF-8 memory text with automatic `Idempotency-Key` and `X-LMOS-Consistency: strong`. |
| `memory_verify_evidence` | `POST /v2/memories/verify` | Verify live SHA-256 cryptographic digest of stored UTF-8 text or byte span. |
| `memory_list_scopes` | `GET /v2/memories/scopes` | Inspect authorized `read_scopes`, `write_scopes`, and `max_classification` for the active token. |

## CLI Options & Environment Variables

| CLI Flag | Environment Fallback | Default | Description |
| :--- | :--- | :--- | :--- |
| `--transport <stdio\|sse>` | `LMOS_MCP_TRANSPORT` | `stdio` | MCP transport mode (`stdio` or HTTP `sse`). |
| `--bind <addr>` | `LMOS_MCP_BIND` | `127.0.0.1:8788` | HTTP listen address when `--transport sse` is selected. |
| `--lmos-url <url>` | `LMOS_URL` | `http://127.0.0.1:8787` | Base URL of the UAMP v0.2 data-plane server. |
| `--lmos-token <token>` | `LMOS_TOKEN` | `""` | Scoped JWT or Endpoint API Key sent via `Authorization: Bearer`. |
| `--default-scope <scope_uri>` | `LMOS_WRITE_SCOPE` | unset | Default Scope URI used when `write_scope` or `read_scopes` is omitted. |
| `--actor-id <id>` | `LMOS_ACTOR_ID` | `lmos-mcp-agent` | Default `actor_id` sent on `memory_ingest`. |

## Transport Endpoints (`--transport sse`)

- `GET /sse`: Opens an SSE stream, emits `event: endpoint` with `/messages?sessionId=<id>`, and pushes `event: message` JSON-RPC responses.
- `POST /messages?sessionId=<id>`: Executes a JSON-RPC 2.0 request, streams the response on `/sse`, and returns HTTP `200` JSON (or `202` for notifications).
- `POST /mcp`: Direct synchronous JSON-RPC 2.0 HTTP endpoint.
- `GET /health`: Health probe returning `{ "status": "healthy", "runtime": "lmos-mcp", "transport": "sse" }`.

## Quick Start

```bash
export LMOS_URL="http://127.0.0.1:8787"
export LMOS_TOKEN="<YOUR_SCOPED_BEARER_TOKEN>"
export LMOS_WRITE_SCOPE="org:acme/dept:engineering"

# stdio mode (for desktop/CLI MCP hosts)
lmos-mcp --transport stdio

# HTTP/SSE mode
lmos-mcp --transport sse --bind 127.0.0.1:8788
```
