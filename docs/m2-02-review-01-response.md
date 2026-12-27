# M2-02 第1回独立レビューへの対応

2026-12-28 ｜ [Issue #17](https://github.com/AkiraMiyakoda/asset-registry/issues/17) ｜ [PR #18](https://github.com/AkiraMiyakoda/asset-registry/pull/18) ｜ [修正前 c5b3b46](https://github.com/AkiraMiyakoda/asset-registry/commit/c5b3b46cb03171e4dcd86edc4f18d31f3b793d66)

管理者は第1回の結果（Critical・High 各0件、Medium・Low 各2件）を承認し、4件の修正を指示した。Codex が修正と自己検証を担当。[第2回独立レビュー](reviews/m2-02-summary.md)で全件 Resolved と判定し、[管理者が承認](m2-02-verification.md#人間による最終承認)した。非公開原文は管理者専用保管先に維持する。

## 指摘別の修正と検証

### M202-01　Medium　試験データの一括回収

[共通の初期化と回収](../apps/api/tests/integration/test_auth.py) に二人目の利用者と資産の発行 ID を渡す。資産側には独自の削除・コミットを残さない。回収トランザクションで5表を排他保護し、表 OID、利用者の集合とメール、初期管理者の監査、試行制限の共通キー、資産と監査の ID・対象・作成記録を確認してから削除と共通枠の復元を行う。セッションは確認済み利用者への外部キーで対応する。

[回収試験](../apps/api/tests/integration/test_asset_schema.py) は実 PostgreSQL の外側トランザクション内で初期化と回収を各 SAVEPOINT に分けた。正常時は初期状態に復帰。管理者マーカー欠落、第三者利用者、資産監査の対象不一致、追加利用者の不一致、共通枠欠落では回収 DELETE が0回で5表の全行を保持。5つの DELETE 後に共通枠復元で例外を発生させた場合も回収直前と全表一致。監査 CHECK 違反と所有判定拒否は別々に検査する。

前提は専用 Compose、空の業務・認証ストア、試験中の排他利用と接続先の照合。匿名監査や利用者に直接結び付かない試行制限はこの前提に依存する。共有 DB での回収は対象外。

### M202-02　Medium　待機の識別

[並行試験](../apps/api/tests/integration/test_assets.py) では別々の ADMIN のエンジンに操作単位でリスナーを登録する。管理番号の制約を指定した INSERT、資産行の SELECT FOR UPDATE それぞれで実行直前に物理 PID を取得。先行は監査後に保持し、後続の `pg_blocking_pids` に先行 PID が含まれるまで待つ。観測接続に片方を置き換えた組は不成立。後続 SQL が未完了であることも確認して解放する。

登録は201と409、編集は200と409。資産1行・版2・先行編集値、作成と更新の監査各1件を確認。対象 SQL の識別は現行の SQLAlchemy 出力に依存する。将来の生成 SQL 変更時は照合条件も点検する。多人数の負荷試験は対象外。

### M202-03　Low　条件付き更新の空結果

[編集 API](../apps/api/app/api/assets.py) で UPDATE RETURNING の結果が空なら監査前に409 `ASSET_VERSION_CONFLICT` を返す。通常競合とは別に、試験接続で対象 UPDATE に偽条件を追加し、実 DB の0行結果、HTTP 応答、ロールバック、資産と監査の前後一致を確認した。監査処理中の DB エラーは既存試験で503を確認。通常操作でこの0行経路が自然発生することは確認していない。

### M202-04　Low　公開範囲

[アーキテクチャ](architecture.md) 冒頭を [OpenAPI](openapi.json) と照合。認証・ヘルスチェックと資産4操作を明記し、未実装の画面・集計・貸出等を区別した。後続機能の動作確認は含まない。

## ローカル回帰

[初回の実測値](m2-02-verification.md) と比較。固定ランタイム、ロックファイル、PostgreSQL 18、既存の品質基準を使用。追加8件は一括回収7条件と0行更新1件。競合試験は既存ケースを強化した。

| 検証 | 修正前 | 修正後 |
| --- | --- | --- |
| API 単体・統合 | 170＋72 | 170＋80 |
| `./scripts/test-db.sh coverage` | 242件、最終92.97% | 250件成功、92.99%（981/1055）、失敗・スキップ0 |
| 環境構築・回収込み合算時間 | 80.50秒 | 84.20秒（+3.70秒）。今回は別 DB で最適化試験も並行したため増分の原因は特定しない |
| Web 単体 | 27件、96.31% | 27件成功、96.31%（157/163）、0.617秒 |
| Chromium E2E | 9件 | 9件成功、37.73秒（環境込み） |
| 合計 | 278件 | 286件成功 |

- `uv run --locked pytest tests/unit` は170件、9.04秒。既存の TestClient 非推奨警告あり。最適化確認は隔離スクリプトの一時コピーで `python -O -m pytest` を使用し、test_assets.py、test_asset_schema.py、test_auth.py の test_owned_lifecycle の計24件成功。合計には重複加算しない。
- 固定版確認、Ruff 整形・Lint、mypy、Web の整形・Lint・型検査・ビルド、OpenAPI・生成型照合、文書相対リンク、差分検査に合格。npm 検出0、Python 68件で除外・検出0。コミット単位の秘密情報検査と必須 CI は PR で追跡する。
- M106-05 の追加5試験は未実施・受容済みのまま。M107-01 は Accepted・改善未実施。その他の制約と後続工程の範囲は初回記録を維持する。
