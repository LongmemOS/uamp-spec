# UAMP 1.0.0 · MCP host guide / ホスト設定

[Manifest](manifest.json) lists the four standard tools and their HTTP mappings. [Discovery](../spec/mcp_tools.uamp-v1.0.json) is the portable JSON-RPC result. The manifest adds `endpoint` to each definition. Neither file installs an executable.

## English

Use the [stdio snippet](mcp-config.example.json) with an already installed compatible adapter on PATH. Configure its origin and scoped credential in the launch environment using `LMOS_URL` and `LMOS_TOKEN`. Keep credentials out of host JSON. Use TLS outside loopback. Verify the installed adapter's actual discovery result before relying on optional fields.

Initialize MCP and request `tools/list`. Find each tool by name. Use `tools/call` with `params.name` and `params.arguments`. Check the RPC error and tool error flag, then read `structuredContent` or decode the JSON text block. Start with `memory_list_scopes`. Restrict both writes and reads to the intended grant.

For ingest, pass `write_scope` and at least one of `content` and `raw_payload`. If both are supplied they must agree. Forward the Idempotency-Key HTTP header for replay. For recall, choose `recall_profile` and one of `as_of`, `as_of_ms` or `as_of_utc` if a historical instant is needed. Verify excerpts against the original UTF-8 bytes before displaying them. Do not normalize or trim them.

## 日本語

互換アダプターを PATH に配置し、[設定例](mcp-config.example.json) をホストに追加します。接続先と認証情報は起動環境の `LMOS_URL` と `LMOS_TOKEN` から渡します。認証情報を設定例に保存しないでください。

初期化後に `tools/list` から標準 4 ツールを名前で選びます。`memory_list_scopes` で権限を確認し、`tools/call` で対象範囲を明示します。書き込みの再試行には同一の Idempotency-Key を使います。検索時点には別名を一つだけ指定します。照合前に原文の空白や Unicode 表現を変更しないでください。

The [HTTP example](../reference_shell/uamp_reference_server.py) runs independently of MCP.
