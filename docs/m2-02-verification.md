# M2-02 資産 API と業務監査の自己検証

2026-12-28 ｜ [Issue #17](https://github.com/AkiraMiyakoda/asset-registry/issues/17) ｜ 基準 `fb6d12d29b36f24fb2976b91734bd00c7e11ad0e` ｜ 独立レビュー・人間の最終承認待ち

[仕様 v0.1.0](specification.md)、[承認設計](m2-01-design.md)、[ADR-0015](adr/0015-asset-model.md)・[0016](adr/0016-asset-api-audit.md)、[試験計画](test-strategy.md#m2-資産管理の検証計画) に従った。Codex が実装と自己検証を担当。管理者は実装、検証、ドラフト PR 作成まで承認した。

## 初回実装時の記録と再確認

以下の初回値は `c5b3b46` の開発時の実測記録。API 行は初回合格時91.83%（966/1052）、同コミットの最終再計測と [CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52169041974) は92.97%（978/1052）。差の原因は確定していない。初回の競合試験では待機者とブロッカーの組を強制できず、所有確認は親子で別々に確定していた。下記の待機・回収の記述にはこの制約がある。[第1回レビュー後の修正と再検証](m2-02-review-01-response.md) を参照。

## 要求と実測

| 対象 | 試験・確認内容 |
| --- | --- |
| FR-004〜006、AC-03・04 の API 部分 | [入力](../apps/api/tests/unit/test_asset_inputs.py) と [実 DB](../apps/api/tests/integration/test_assets.py) で ASCII 判定後の大文字化、空白・改行・NULL、コードポイント、未知欄、厳格な版と上限、分割受信の両上限を確認。4状態で訂正し管理番号は保持。旧版は同値でも409、一致・同値なら版・日時・監査は不変 |
| 検索・整合性 | 管理番号または名称、カテゴリ・状態、記号のリテラル一致、0件と範囲外、ページ順を確認。単一 SQL の CTE で件数と明細を取得。登録の未確定中と確定後で両者が一致 |
| FR-002、NFR-002〜004、AC-02・11 の API 部分 | 両ロールの参照、ADMIN 書き込み、MEMBER の403、未認証・失効の401、Origin・CSRF、対象非開示。M201-01 は login・複数回の me、再ログイン・別セッション、失効と識別子単独の拒否。M201-04 は JSON 数値字句と安全整数境界 |
| FR-011、AC-08 の記録部分 | [移行試験](../apps/api/tests/integration/test_asset_schema.py) で9操作の主体・対象と NULL、禁止列と削除、既存データ保持、不適合監査の移行拒否、資産のみ・資産監査のみでも巻き戻し拒否を確認。変更と同一接続で追加し、自由入力を複製しない。旧値の復元機能はない |
| M201-03 | 2人の ADMIN が独立した接続で同じ正規形の番号を登録、同じ版を編集。先行監査後に止め、後続の DB 待機を観測。登録は201と409、編集は200と409で監査各1件。本人・セッション・版・接続の再照合を観測。再確認結果の内部 ID 差し替えと監査処理内の DB 拒否を試験用に模擬し、確定前拒否・変更取消・接続返却を確認 |
| NFR-007・011、M201-02 | [ログ試験](../apps/api/tests/integration/test_asset_logs.py) でホストの Uvicorn（ポート競合防止に継承ソケット使用）と Docker の stdout・stderr を検査。200・422・403 の要求 ID、ルート、メソッド、状態、処理時間を照合。検索語・符号化値・クエリ・試験資格情報・Cookie・CSRF・識別子の混入なし。別途ローカル Vite の接続先を利用不可にした502で固定エラーのみ、検索語の出力なし |

空 DB は Compose で head 適用・再適用。既存データの移行は隔離 DB の外側トランザクション内で Alembic の移行関数を実行し、ユーザー・セッション・試行制限・監査を前後比較した。既存の移行は変更していない。認証試験の不正マーカーは DB の CHECK 違反と、読取結果を差し替えた所有確認拒否を分けて試験した。資産試験は表識別子と発行 ID、資産監査、追加利用者を照合し、所有不一致時は削除しない。

## 実行環境と回帰

Linux x86_64、固定 Python 3.14.11・uv 0.13.9、Node.js 24.24.0・npm 11.21.3、隔離 Compose の PostgreSQL 18。作業用の仮想環境とキャッシュを分離した。通常の開発 DB への移行は行っていない。

| コマンド（API は apps/api、Web は apps/web） | 結果 |
| --- | --- |
| `./scripts/check-runtime.sh`、`uv run --locked ruff check .`、`ruff format --check .`、`mypy app migrations scripts tests` | 固定版一致、整形・Lint・型検査成功 |
| `uv run --locked pytest tests/unit`、ルートの `./scripts/test-db.sh coverage` | 単体170件、統合72件、合算242件成功、スキップ0、行91.83%（966/1052）。合算は環境構築・回収込み約80秒 |
| `npm run check`、`npm run test:coverage`、ルートの `./scripts/test-db.sh e2e` | 整形・Lint・型検査・ビルド成功、Web 27件、行96.31%（157/163）、Chromium 9件成功 |
| `./scripts/check-contract.sh` | 正本と生成型一致。基準からの既存パス差分なし、既存モデルの変更は Identity と ErrorBody のみ。新規は資産2パス4操作と5モデル |
| `./scripts/check-dependencies.sh` | npm 検出0、Python 68件、除外・検出0 |

既存255件に単体17件と統合6件を追加。初回の備考バリデーター名衝突、非同期試験の指定漏れ、同名ファイルの収集エラー、E2E 初期化モックの不足は修正・再検証した。Docker ビルダーの書込先は一時領域に分離した。秘密情報検査と必須7チェックの対象 SHA・結果は PR で追跡する。

## 境界と引継ぎ

- 最終 DB 時刻検査からコミットまでの時間経過は排除できない。複数ページにまたがる固定スナップショットは保証しない。実運用規模の部分一致検索性能、外部プロキシ・HTTPS、長時間・複数ワーカーの検証は後続工程。
- M2-03 は履歴照合・複数タブ・BFCache・遅延応答・Web 数値と Unicode 境界、M2-04 は集計と総合検証。AC-02・11 の未実装業務、貸出中の他人情報非開示は M3 以降。監査閲覧と CSV は M4、AC-13 復元演習は M5。
- M106-05 の追加5試験は受容済み・未実施のまま。M107-01 は Accepted・改善未実施。実時間12時間、新規 OS、Safari・iOS 実機等は [M1 の制約](m1-08-verification.md) を引き継ぐ。
