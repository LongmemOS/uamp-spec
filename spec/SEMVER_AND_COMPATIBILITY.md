# UAMP 1.0 GA · Compatibility policy / 互換性方針

## English

### Stable contract

This freeze follows SemVer 2.0. A patch may clarify wording or correct a defect without changing the contract. A minor release may add only backward-compatible optional fields. Throughout 1.x, readers must tolerate unknown response fields and writers must preserve existing meanings. No removal, required addition, type change, default change, status change, narrower accepted input or changed byte, time or scope semantics is permitted. Changing the meaning of an existing tool also requires a major release.

Announce deprecation in the change log and schema at least two minor versions or six months in advance. Name the replacement, migration steps and earliest major removal. Notice never authorizes removal within 1.x. Keep old clients in regression tests, including replay, temporal boundaries and negative authorization cases.

### Verifiable Offline Exit & Runtime Portability

The data plane permits authorized individual writes, queries and evidence checks. It has no unapproved bulk plaintext export interface. An exit requires separate authorization, a bounded scope, an accountable operator and a protected transfer. A valid checksum alone does not establish authorization or the origin of an archive. These are acceptance procedures, not a claim that a particular service has passed.

**Drill A — replace a runtime.** Record the authorized scope set, representative event identifiers, byte ranges and hashes. Switch the downstream model or orchestration framework while keeping the same store. Repeat the queries and verification under equivalent grants. Pass only if known records, evidence and denial behavior survive without re-ingest, rebuilding or re-indexing. Generated prose and ranking need not be identical. This does not prove offline recovery.

**Drill B — verify an offline exit.** Obtain an approved encrypted structured package with a signed manifest, scope inventory, record counts and integrity metadata. Disconnect the original service. On a separate offline host authenticate the manifest against a trusted key, decrypt locally and import into an independent reader. Reconcile every authorized identifier, scope, sequence, validity interval, replacement link, original UTF-8 length and SHA-256. Re-run current and historical searches and verify a nonzero byte range. Reject a modified record, a broken link or an out-of-scope record. Pass only with exact reconciliation and no dependency on the original service. This does not promise identical ranking or online round trips. The sample adapter does not issue or decrypt exit packages.

## 日本語

### 凍結する契約

SemVer 2.0 に従う。パッチ版では契約を変えずに記述の明確化と不具合修正を行う。マイナー版で追加できるのは後方互換性のある任意項目に限る。1.x の間、利用側は応答の未知の項目を許容し、提供側は既存の意味を維持する。項目の削除、必須化、型・既定値・応答コードの変更、入力範囲の縮小、バイト位置・時刻・権限範囲の解釈変更は禁止する。既存ツールの意味を変える場合もメジャー版の更新を要する。

非推奨化は少なくともマイナー版二回分または六か月前に、変更履歴とスキーマで予告する。代替手段、移行手順、削除できる最初のメジャー版を明記する。予告後も 1.x 内では削除しない。旧クライアントによる再送、時刻境界、権限拒否の回帰試験を継続する。

### 検証可能なオフライン移行と実行環境の可搬性

データ面では権限に基づく個別の登録、検索、証拠の照合を行う。承認なしに平文を一括取得する機能は設けない。移行には別途承認、対象範囲の確定、責任者の記録、安全な受け渡しが必要となる。ハッシュの一致だけでは権限も出所も証明できない。以下は受入手順であり、個別製品の合格を保証するものではない。

**演習 A — 実行環境の交換。** 許可範囲、代表的なイベント識別子、バイト区間、ハッシュを記録する。保存先を維持して下流のモデルまたは制御フレームワークを交換し、同等の権限で再検索・照合する。再登録、再構築、索引の再作成なしで既知の記録と証拠が一致し、権限外の要求が拒否されれば合格とする。生成文や順位の一致は求めず、オフライン復元は別に検証する。

**演習 B — オフライン移行の検証。** 署名付き目録、対象範囲、件数、整合性情報を含む承認済みの暗号化パッケージを受け取る。元のサービスを切り離し、別のオフライン端末で信頼済みの鍵により目録を検証する。端末内で復号し、独立した閲覧環境へ取り込む。全件の識別子、権限範囲、順序、有効期間、置換関係、原文の UTF-8 バイト長と SHA-256 を照合する。現在・過去の検索と先頭以外から始まる区間の検証を行う。改ざん、参照切れ、範囲外の混入を拒否し、元のサービスに依存せず全件が一致した場合のみ合格とする。同一順位やオンラインでの往復移行は保証しない。参考実装は移行用パッケージの発行・復号を行わない。
