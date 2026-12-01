# 72時間隔離ブラックボックス評価ガイド（`eval.longmemos.com`）

**プロトコル:** [UAMP `v0.2.0`](https://github.com/LongmemOS/uamp-spec/releases/tag/v0.2.0)（`OpenAPI 3.1.0`） · **ゲートウェイエンドポイント:** `https://eval.longmemos.com` · **凍結コア指紋プレフィックス:** `6fe5dc92`（完全版 SHA-256: `6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`）

> **言語:** [English](./EVAL_72H_GUIDE.md) | 日本語（本ドキュメント） | [简体中文](./EVAL_72H_GUIDE.zh-CN.md) · **関連リソース:** [公式サイト (JA)](https://longmemos.com/ja) | [技術レポート (Zenodo DOI)](https://doi.org/10.5281/zenodo.24623205) | [UAMP v0.2.0 仕様・SDK](https://github.com/LongmemOS/uamp-spec/releases/tag/v0.2.0)

本ガイドは、外部の第三者評価者・情報システム部門（情シス）・SIパートナーの皆様が、`https://eval.longmemos.com` 上で自己完結型の公開検証フィクスチャ（`examples/fixtures/uamp_walkthrough_10q.json`）、外部 Python パッケージ依存なし、かつ厳格な **Stage-S / Stage-A / Stage-J の物理鍵分離** に基づく **10問エンドツーエンド実機検証** を再現するための実操マニュアルです。

> **評価スコープに関する注記:** 同梱の 10問検証フィクスチャ（`uamp-protocol-walkthrough-v1`、計 140 ターン、外部データセットのダウンロード不要）は、**3分間で UAMP プロトコル契約・S/A/J 物理鍵分離・二重 SHA-256 検証を一通り確認するためのウォークスルー専用** です（ネイティブ単発 `top_k=20`、クライアント側クエリ拡張なし）。5 ベンチマーク全 10,957 問の長期記憶評価スコアおよびオフライン監査ログは [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) をご参照ください。独自の JSON / JSONL データセットを用いたエンドツーエンド評価を行う場合は、`--fixture <path>` オプションで差し替え可能です。

---

## 1. ゼロトラスト構成：S / A / J の物理分離と鍵分離設計

LongMemOS は、決定論的な記憶の読み書き・検索処理（**Stage-S**）を、下流の LLM 回答生成（**Stage-A**）および LLM 判定評価（**Stage-J**）から物理的に完全分離しています。

| ステージ | 実行場所 | 接続先エンドポイント | 使用クレデンシャル | 送信データ・分離境界 |
| :--- | :--- | :--- | :--- | :--- |
| **Stage-S**（記憶書き込み・検索・SHA-256 検証） | 東京隔離サンドボックス（`eval.longmemos.com`） | `https://eval.longmemos.com/v2/memories/*` | `LMOS_EVAL_KEY`（72時間限定・スコープ分離トークン） | **送信先 1（`eval.longmemos.com` 東京検証ゲートウェイ）：** 投入された対話ターン、検索クエリ、および verify 用バイト範囲・ハッシュを受信します。書き込み・インデックス経路で **書き込み時 LLM 呼び出し 0 回 / 埋め込みモデル 0 回**。コンテナは外部インターネットへの送信経路を持たず、72時間経過後または手動失効後にディスク上を `0` バイトへ完全消去します。 |
| **Stage-A**（Reader 回答生成推論） | **検証者端末 → `READER_BASE_URL`** | 検証者が設定した Reader エンドポイント（`READER_BASE_URL`。既定 `deepseek-v4.1-flash-1017`、環境変数で自社準拠エンドポイントやローカルモデルへ切替可） | `READER_API_KEY`（検証者自身の API キー） | **送信先 2（`READER_BASE_URL`）：** 検証者端末から直接接続し、**設問 ＋ 検索で取得された最大 20 件の平文抜粋および根拠 ID（`event_id`）** を送信します。**検証者の `READER_API_KEY`、生成回答、参照正解、および判定スコアは `eval.longmemos.com` へ一切送信されません。** |
| **Stage-J**（Judge スコアリング判定） | **検証者端末 → `JUDGE_BASE_URL`** | 検証者が設定した Judge エンドポイント（`JUDGE_BASE_URL`。既定 `gpt-4o-2024-08-06`、環境変数で自社準拠エンドポイントやローカルモデルへ切替可） | `JUDGE_API_KEY`（検証者自身の API キー） | **送信先 3（`JUDGE_BASE_URL`）：** 検証者端末から直接接続し、**設問、Stage-A 生成回答、および回答可能設問の参照正解** を送信します。**検証者の `JUDGE_API_KEY`、生成回答、参照正解、および判定スコアは `eval.longmemos.com` へ一切送信されません。** |

> **3 つの送信先と機密データ評価に関するご注意：**
> - **明確な分離と 3 つのデータ送信先：** 検証者の **LLM API キー（`READER_API_KEY` / `JUDGE_API_KEY`）、生成回答、参照正解、および判定スコアは `eval.longmemos.com` へ一切送信されません**。一方、エンドツーエンド検証では次の 3 つの送信先が発生します：**Stage-S**（`eval.longmemos.com` 東京ゲートウェイ：対話ターン・検索クエリ等）、**Stage-A**（`READER_BASE_URL`：設問と最大 20 件の検索結果抜粋・根拠 ID）、**Stage-J**（`JUDGE_BASE_URL`：設問・生成回答・回答可能設問の参照正解）。
> - **エンドポイント切替と既定の合成サンプル：** 既定の Reader / Judge エンドポイントは環境変数（`READER_BASE_URL` / `JUDGE_BASE_URL`）により検証者ご自身の準拠エンドポイントやローカル LLM へ変更可能です。既定の 10 問ウォークスルーでは合成フィクスチャ **`Project Horizon`**（`examples/fixtures/uamp_walkthrough_10q.json`）を使用しています。
> - **機密データの取り扱い（`--fixture <path>`）：** `--fixture <path>` で社内データや機密データを投入される場合は、上記 3 つのデータ送信先すべてが貴社・貴機関のコンプライアンス要件を満たすことを事前にご確認いただくか、**`eval@longmemos.com`** までご連絡のうえ **NDA 締結下のオフライン・完全閉域（エアギャップ）バイナリ検証環境** をご申請ください。

**コアのソースコードや生バイナリ配布なしでブラックボックス検証が成立する理由:**
- 商用クローズドソースの検索エンジンコア（`6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`）は、`eval.longmemos.com` 背後の読み取り専用・隔離サンドボックス内で稼働しています。
- すべての `/v2/health` 応答は、`"core_binary_sha256_prefix": "6fe5dc92"`、`"embedded_models": false`、および `"write_path_llm_calls": 0` をリアルタイムに証明します。
- 検索で返却される各レコードには `sha256_digest` と `utf8_byte_span` が付与され、`/v2/memories/verify` でのライブ検証に加えて検証者端末側でも SHA-256 を独立再計算できるため、書き込みから検索取得まで一切改ざんされていないことを暗号学的に検証できます。

---

## 2. 自己完結型検証フィクスチャと 10 問の内訳

全 **140 ターンの対話データ**（架空のエンジニアリング協業プロジェクト `Project Horizon` の 7 セッション）と 10 問の固定検証セットは、[`examples/fixtures/uamp_walkthrough_10q.json`](../examples/fixtures/uamp_walkthrough_10q.json) にバンドルされています（`fixture_id: uamp-protocol-walkthrough-v1`、外部ダウンロード不要）。

| # | `item_id` | カテゴリ | 検証ポイント |
|---:|---|---|---|
| 1 | `uamp_q01` | `factual-id` | 監査チケット番号および準拠規格の正確な検索（`SEC-4829`、`SOC 2 Type II`） |
| 2 | `uamp_q02` | `factual-id` | エッジセンサー型番およびファームウェア版の正確な検索（`HZN-420B`、`v3.4.2`） |
| 3 | `uamp_q03` | `temporal` | 相対的な曜日表現から具体日付への解決（`2026-03-23`） |
| 4 | `uamp_q04` | `temporal` | 延期再設定後の本番切替日の解決（`2026-05-04`） |
| 5 | `uamp_q05` | `state-update` | セッション横断での上書き状態遷移の追跡（`eu-central-1` フランクフルト） |
| 6 | `uamp_q06` | `state-update` | 保持ポリシー変更の最新状態追跡（`30 days`） |
| 7 | `uamp_q07` | `multi-cue` | 予算上限・食事制限など複数セッションにまたがる複合条件統合 |
| 8 | `uamp_q08` | `multi-cue` | 複数リージョン構成の月額クラウド予算合算（`$12,000/month`） |
| 9 | `uamp_q09` | `abstention` | 誤前提・未言及の給与賞与に対する根拠なき回答の抑制（棄却判定） |
| 10 | `uamp_q10` | `abstention` | 誤前提・未言及の出張手配に対する根拠なき回答の抑制（棄却判定） |

---

## 3. 事前準備（Python 3.9+ 標準ライブラリのみで動作）

[`examples/eval_10q_walkthrough.py`](../examples/eval_10q_walkthrough.py) は **Python 標準ライブラリのみ** で動作するため、`pip install` による外部パッケージ導入は一切不要です。

`eval@longmemos.com` から発行された評価用キー `LMOS_EVAL_KEY` と、検証者ご自身の `READER_API_KEY`・`JUDGE_API_KEY` を環境変数に設定します。

```bash
python -m venv .venv
export LMOS_EVAL_KEY="lmos_eval_***REDACTED***"
export READER_BASE_URL="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
export READER_MODEL="deepseek-v4.1-flash-1017"
export READER_API_KEY="sk-***REDACTED***"
export JUDGE_BASE_URL="https://aihubmix.com/v1"
export JUDGE_MODEL="gpt-4o-2024-08-06"
export JUDGE_API_KEY="sk-***REDACTED***"
```

```powershell
python -m venv .venv
$env:LMOS_EVAL_KEY = "lmos_eval_***REDACTED***"
$env:READER_BASE_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
$env:READER_MODEL = "deepseek-v4.1-flash-1017"
$env:READER_API_KEY = "sk-***REDACTED***"
$env:JUDGE_BASE_URL = "https://aihubmix.com/v1"
$env:JUDGE_MODEL = "gpt-4o-2024-08-06"
$env:JUDGE_API_KEY = "sk-***REDACTED***"
```

*（既定の `READER_BASE_URL` / `JUDGE_BASE_URL` はいずれも環境変数で自社準拠の OpenAI 互換エンドポイントまたはローカルモデルへ切り替え可能です。スクリプトは API レスポンス内の `model` フィールドが指定した `READER_MODEL` / `JUDGE_MODEL` と一致するかを厳密に照合します。）*

---

## 4. 6 ステップ実機ウォークスルー手順

### Step 1 — 匿名ヘルスチェック、凍結コア指紋確認、および `401` 認可ガード検証

TLS 1.3 通信、仕様バージョン `uamp_spec_version: "0.2.0"`、凍結コア指紋プレフィックス `core_binary_sha256_prefix: "6fe5dc92"`、`embedded_models: false`、`write_path_llm_calls: 0` を確認し、未認証リクエストが `HTTP 401` で即時拒否されることを検証します。

```bash
curl -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

```powershell
curl.exe -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

![Step 1 ヘルスチェックと 401 認可ガード](./assets/eval-walkthrough/01_health_and_401_guard.png)

---

### Step 2 — Stage-S ターン単位投入（140 ターン・`0`-LLM 永続化）

同梱の `uamp_walkthrough_10q.json`（または `--fixture <path>` で指定した独自の JSON/JSONL データセット）を読み込み、`Project Horizon` 7 セッション・計 **140 対話ターン** を各ターンの RFC3339 タイムスタンプおよび発話者属性を保持したまま、`X-LMOS-Consistency: strong` および決定論的 `Idempotency-Key` ヘッダ付きで `https://eval.longmemos.com/v2/memories/ingest` へ投入します。

```bash
python examples/eval_10q_walkthrough.py --step ingest
```

```powershell
python examples/eval_10q_walkthrough.py --step ingest
```

![Step 2 Stage-S ターン単位投入](./assets/eval-walkthrough/02_stage_s_ingest.png)

---

### Step 3 — Stage-S ネイティブ検索（`top_k=20`）と二重 SHA-256 検証

全 10 問に対して単発ネイティブ UAMP 検索（`/v2/memories/recall`、`top_k=20`）を実行し、取得した各根拠テキスト範囲について `/v2/memories/verify` と検証者端末側でのローカル SHA-256 再計算を突き合わせます（実測値：`10/10 verify_ok=true`、`sha256_match=true`、サーバー側検索レイテンシ `P50=63.84 ms`、`P95=69.03 ms`）。

```bash
python examples/eval_10q_walkthrough.py --step recall-verify
```

```powershell
python examples/eval_10q_walkthrough.py --step recall-verify
```

![Step 3 Stage-S 検索と二重 SHA-256 検証](./assets/eval-walkthrough/03_stage_s_recall_and_verify.png)

---

### Step 4 — ゼロトラスト境界の実証：Stage-A ローカル Reader（`deepseek-v4.1-flash-1017`）

検証スクリプトは Step 3 で暗号学的に検証済みの平文ターンをローカルで読み込み、設問と最大 20 件の検索抜粋および根拠 ID（`event_id`）のみを **検証者指定の Reader エンドポイント**（`READER_BASE_URL` ＋ `READER_API_KEY`、実応答モデル `deepseek-v4.1-flash-1017` を照合）へ直接送信します。お客様の LLM API キー、生成回答、参照正解、および判定スコアは `eval.longmemos.com` 側へ一切送信されません：

```bash
python examples/eval_10q_walkthrough.py --step reader
```

```powershell
python examples/eval_10q_walkthrough.py --step reader
```

![Step 4 Stage-A ローカル Reader 推論](./assets/eval-walkthrough/04_stage_a_local_reader.png)

---

### Step 5 — Stage-J ローカル Judge（`gpt-4o-2024-08-06`）採点と 10 問サマリー

検証者端末上の Judge モデル（`gpt-4o-2024-08-06`）で全 10 問を採点します（クライアント側クエリ拡張なしの単発 `top_k=20` ネイティブ検索で `10/10 = 100.0%`、`10/10` 二重 SHA-256 検証通過、Stage-A ＋ Stage-J のローカル推論合計コスト `$0.01485`）。

```bash
python examples/eval_10q_walkthrough.py --step judge
```

```powershell
python examples/eval_10q_walkthrough.py --step judge
```

![Step 5 Stage-J ローカル判定とサマリー](./assets/eval-walkthrough/05_stage_j_judge_and_summary.png)

---

### Step 6 — 評価キーの失効・0 バイト完全消去・`401` 遮断の再確認

評価完了時（または 72 時間の有効期限到達時）にゲートウェイ運用側が評価キーを失効させ、該当テナント用の隔離サンドボックス領域をディスク上で `0` バイトへ物理的に完全消去します。以降、同一キーでの再アクセスは即座に `HTTP 401` で遮断されます。

```bash
python examples/eval_10q_walkthrough.py --step check-revoked
```

```powershell
python examples/eval_10q_walkthrough.py --step check-revoked
```

![Step 6 失効・完全消去・401 遮断確認](./assets/eval-walkthrough/06_revoke_purge_401_check.png)

---

## 5. 異常系パスの確認とトラブルシューティング（`401` および `409`）

以下のコマンドで自動化された異常系テストを直接実行できます。

```bash
python examples/eval_10q_walkthrough.py --step exception-checks
```

```powershell
python examples/eval_10q_walkthrough.py --step exception-checks
```

### A. `Authorization` ヘッダの欠落または不正トークン（`HTTP 401`）

`Authorization: Bearer <LMOS_EVAL_KEY>` を省略した場合や、不正・失効済みキーを送信した場合は、RFC 7807 `application/problem+json` 形式で `error_code: "AUTH_INVALID_TOKEN"` が返却されます。

```bash
curl -sS -X POST https://eval.longmemos.com/v2/memories/recall \
  -H "Content-Type: application/json" \
  -d '{"query":"auth probe","top_k":1}' | python -m json.tool
```

```powershell
'{"query":"auth probe","top_k":1}' | curl.exe -sS -X POST https://eval.longmemos.com/v2/memories/recall -H "Content-Type: application/json" --data-binary "@-" | python -m json.tool
```

実際のレスポンス例（`401 Unauthorized`）：

```json
{
  "detail": "missing or malformed bearer token",
  "error_code": "AUTH_INVALID_TOKEN",
  "instance": "/v2/memories/recall",
  "status": 401,
  "title": "Unauthorized",
  "type": "https://uamp.longmemos.com/errors/auth-invalid-token"
}
```

### B. 同一 `Idempotency-Key` に対する異なるペイロードの再利用（`HTTP 409`）

- 同じ `Idempotency-Key` で **完全に同一** のペイロードを再送した場合は安全に `HTTP 200`（`"idempotency_replayed": true` および元の受領レシート）が返ります。
- 同じ `Idempotency-Key` で **内容を変更した** ペイロードを送信した場合は `HTTP 409`（`IDEMPOTENCY_PAYLOAD_CONFLICT`）が返ります。

```json
{
  "detail": "Idempotency-Key reused with different payload",
  "error_code": "IDEMPOTENCY_PAYLOAD_CONFLICT",
  "instance": "/v2/memories/ingest",
  "status": 409,
  "title": "Idempotency Conflict",
  "type": "https://uamp.longmemos.com/errors/idempotency-payload-conflict"
}
```

**対処方法:** `Idempotency-Key` は `(scope, turn_id, sha256(raw_payload)[:12])` のようにペイロード内容から決定論的に導出するか、ペイロードを変更するたびに新しい UUIDv7 を生成してください。

---

## 6. 72 時間評価キーの発行申請・よくある質問（FAQ）

- **72時間評価キーの申請方法:** ご所属機関・プロジェクト識別名およびご希望の評価実施時間帯（UTC）を記載のうえ、**`eval@longmemos.com`** までご連絡ください（日本語での申請・やり取りにも対応しています）。72時間有効な専用スコープ分離 `LMOS_EVAL_KEY`（規定上限：`50,000` イベント、`200 MiB` ストレージ、`20 QPS`、`top_k <= 100`）を発行いたします。詳細は [`LongmemOS/longmemos-benchmarks/VERIFICATION_REQUEST.ja.md`](https://github.com/LongmemOS/longmemos-benchmarks/blob/main/VERIFICATION_REQUEST.ja.md) もご覧ください。
- **自社固有データセットでのテストや `curl` / 独自クライアントからの呼び出しは可能ですか？** はい、可能です。同梱のフィクスチャスキーマに準拠した独自の JSON または JSONL ファイルを `--fixture <path>` で指定できるほか、`curl`、`sdks/` 配下のゼロ依存 Python / TypeScript SDK、または任意の HTTP クライアントから [`uamp-spec/openapi.yaml`](../uamp-spec/openapi.yaml) 準拠の全エンドポイントを直接呼び出せます。なお、既定のウォークスルーは合成サンプル `Project Horizon` を用いています。`--fixture <path>` で社内データや機密データを評価する場合は、上記 3 つのデータ送信先（**Stage-S** `eval.longmemos.com`、**Stage-A** `READER_BASE_URL`、**Stage-J** `JUDGE_BASE_URL`）すべてのコンプライアンス適合性を事前にご確認いただくか（環境変数により準拠エンドポイント・ローカルモデルへ切替可能）、**`eval@longmemos.com`** まで **NDA 締結下のオフライン・完全閉域バイナリ検証環境** をご申請ください。5 ベンチマーク・計 10,957 問の長期縦断評価スコアは [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) をご参照ください。
- **LLM API キー・生成回答・参照正解・判定スコアが `eval.longmemos.com` に送信されないことをどのように証明できますか？** Step 2〜5 の実行中に `tcpdump`、Wireshark、または送信プロキシ（`HTTPS_PROXY`）で通信監視を行ってください。`LMOS_EVAL_KEY` を含む通信は **Stage-S**（`eval.longmemos.com`）のみに送信され、**Stage-A**（`READER_API_KEY`、設問＋最大 20 件の検索結果抜粋・根拠 ID）と **Stage-J**（`JUDGE_API_KEY`、設問・生成回答・回答可能設問の参照正解）の通信は検証者が設定した `READER_BASE_URL` / `JUDGE_BASE_URL` ホストのみへ直接送信されることを確認できます。
- **72時間経過後の検証データはどうなりますか？** 1時間ごとの定期パージタイマーおよび運用者による手動失効（`--purge`）により、期限切れテナントのサンドボックスディレクトリはディスク上から完全に消去されます（残存データ `0` バイト）。
- **公式ドキュメント・技術レポート・仕様リポジトリ:** [LongMemOS 日本語公式サイト](https://longmemos.com/ja) · [技術レポート（Zenodo DOI: 10.5281/zenodo.24623205）](https://doi.org/10.5281/zenodo.24623205) · [UAMP v0.2.0 仕様・SDK リリース](https://github.com/LongmemOS/uamp-spec/releases/tag/v0.2.0)
