# UAMP v1.0.0 · Universal Auditable Memory Protocol

[日本語ガイド](#日本語ガイド)

One write, a scoped search and a byte-level check let an agent show where an answer came from.

To verify the release, check out [the v1.0.0 tag](https://github.com/LongmemOS/uamp-spec/tree/v1.0.0) and use the `SHA256SUMS.txt` from that same tag. The manifest includes the README, which can change on `main`.

## Start locally

Use Python 3.11 or newer with SQLite FTS5. No account or model is needed. Run these commands from the repository root in two terminals. Use a fresh environment without production credentials.

1. Start the disposable loopback service with `python reference_shell/uamp_reference_server.py --port 0`. It prints its assigned port.
2. Set `UAMP_ORIGIN` to the loopback HTTP origin with the printed port. In a POSIX shell run `python conformance/uamp_v10_conformance.py --base-url "$UAMP_ORIGIN"`.
3. Expect 41 checks for one identity. Stop the service with Ctrl+C. Its in-memory records disappear.

For the **44-check** suite, supply two distinct short-lived values through `UAMP_TOKEN` and `UAMP_PEER_TOKEN` to both processes before starting. The test scopes are `org:acme/dept:ops` and `org:acme/dept:design`. This test writes records. Use a disposable store. The reference service implements HTTP only.

## Read the contract

| Resource | What to check |
|---|---|
| [OpenAPI 3.1.0](spec/openapi.uamp-v1.0.yaml) | Five HTTP routes, time fields, replay and typed errors |
| [MCP discovery](spec/mcp_tools.uamp-v1.0.json) | Four definitions, input and output schemas, tool hints |
| [Adapter contract](lmos-mcp/manifest.json) · [host guide](lmos-mcp/README.md) | Endpoint mappings and host setup |
| [Versioning and offline exit](spec/SEMVER_AND_COMPATIBILITY.md) | Compatibility rules and two acceptance drills |
| [Reference service](reference_shell/uamp_reference_server.py) · [HTTP suite](conformance/uamp_v10_conformance.py) | Standard-library implementation and executable checks |

The root [openapi.yaml](openapi.yaml) and [previous path](uamp-spec/openapi.yaml) are identical copies of the versioned contract. The [Python](sdks/python/) and [TypeScript](sdks/typescript/) SDKs retain their own versions. The [earlier release notes](RELEASE_NOTES_v0.2.0.md) describe a historical subset.

## Interoperability

**LongMemOS Enterprise v2.6.1 GA** is the closed-source commercial reference implementation of UAMP v1.0.0. It passed **44/44 black-box HTTP conformance checks**. Separate MCP tests on `/uamp/v2` and `/uamp/v0.3` verified the definitions and calls for the four standard tools below. Match tools by name so that additional vendor tools can coexist with them. The protocol, transport and product have separate version numbers.

[ZeroOS v2.2.0-GA](https://zeroosai.com/) supports bring-your-own-memory (BYOM) integrations through the `ZeroMemoryPort` service provider interface (SPI). Use `longmemos` for the default provider, `http_adapter` for an HTTP service or `none` to run without memory.

[Integration guide](https://longmemos.com/integrate) · [Read-only sandbox, no sign-in](https://sandbox.longmemos.com) · [Trust Center v6 · signed release artifacts](https://longmemos.com/trust)

| Tool | HTTP | Use |
|---|---|---|
| `memory_list_scopes` | GET `/v2/memories/scopes` | Inspect grants before choosing a scope |
| `memory_ingest` | POST `/v2/memories/ingest` | Supply `write_scope` and `content` or `raw_payload`. Keep the same Idempotency-Key for retries of one write. |
| `memory_recall` | POST `/v2/memories/recall` | Send a query and explicit read scopes. Use `standard` or `deep` with an optional validity instant. |
| `memory_verify_evidence` | POST `/v2/memories/verify` | Compare SHA-256 for the original event or an explicit half-open UTF-8 byte range. |

Health is HTTP-only at `GET /v2/health`. Validity includes the start and excludes the end. Use a single time alias per boundary. For example, the bytes [1, 4) in `A海B` encode `海`. A verified excerpt establishes a match to the requested bytes. It cannot establish the truth of a generated answer. When comparing retrieval conditions, use **Cognition-On / Cognition-Off**.

## 日本語ガイド

UAMP は、記録・検索・原文の照合を共通の手順で扱うための仕様です。まず [HTTP 仕様](spec/openapi.uamp-v1.0.yaml) と [ツール定義](spec/mcp_tools.uamp-v1.0.json) を確認してください。

1. Python 3.11 以上と SQLite FTS5 を用意します。テスト専用の端末で `python reference_shell/uamp_reference_server.py --port 0` を実行します。
2. 表示されたポートを使い、ループバック用の HTTP オリジンを `UAMP_ORIGIN` に設定します。別の端末で `python conformance/uamp_v10_conformance.py --base-url "$UAMP_ORIGIN"` を実行します。
3. 通常は 41 項目です。両方のプロセスに異なる一時認証情報を `UAMP_TOKEN` と `UAMP_PEER_TOKEN` で渡すと、権限分離を含む 44 項目を確認できます。テストは書き込みを伴います。終了時は Ctrl+C で停止してください。

**LongMemOS Enterprise v2.6.1 GA** は、商用のクローズドソース参照実装です。UAMP v1.0.0 の HTTP ブラックボックス適合試験で全項目に合格しました（**44/44**）。MCP についても、両方の RPC 経路で標準 4 ツールの定義と呼び出しを確認しました。拡張ツールがある場合は名前で識別してください。

[ZeroOS v2.2.0-GA](https://zeroosai.com/) では、BYOM 用の `ZeroMemoryPort` SPI を通じてメモリの接続先を選べます。標準の `longmemos`、外部 HTTP サービス向けの `http_adapter`、メモリを使わない `none` の 3 通りです。

[連携ガイド](https://longmemos.com/ja/integrate) · [ログイン不要の読み取り専用サンドボックス](https://sandbox.longmemos.com) · [Trust Center v6 で署名済みの配布物を確認](https://longmemos.com/ja/trust)

読み書きの前に許可範囲を確認します。有効期間は開始を含み終了を含みません。原文照合の位置は UTF-8 のバイト数で指定します。移行時は [互換性とオフライン移行の手順](spec/SEMVER_AND_COMPATIBILITY.md) を参照してください。比較表の表記は Cognition-On / Cognition-Off です。

## License

[Apache License 2.0](LICENSE) covers this repository. Enterprise software and model weights are distributed separately.
