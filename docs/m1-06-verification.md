# M1-06 認可基盤の実装・検証・最終承認

2026-12-28、[Issue #8](https://github.com/AkiraMiyakoda/asset-registry/issues/8)。基準 main は `25209cadcc6f149448f317f201f03eb2d1e410fc`、実装は `b47addac18d570d835ff29d07463777c88933391`。仕様 v0.1.0 FR-002、NFR-002、AC-01・02・11の関連範囲。管理者が実装開始時に[ADR-0014](adr/0014-authorization.md)の方針を承認。Codexで調査、設計、変更、自己検証、GitHub起票を実施。以下の自己検証は初回提出時の記録。修正後の結果は末尾の最終承認記録を参照。

## 実装と境界

- 22操作を静的に定義し、未定義の許可を防ぐ。本人のパスワード変更に適用。業務APIと画面は後続で適用する。Webは既存の生成型を使えるため変更なし。
- 認証からHTTP境界、JSON制限、エラー、ログ、Origin・Cookie・CSRF取得を抽出。旧認証の解析例外試験はパッチ先を移動。認証とヘルスチェックの公開契約、依存、DB移行、CIの変更なし。
- 隔離DB内のみ仮のテーブルを作成。テスト内で構築したアプリにのみ仮ルートを追加。ロール更新は移行ロールで模擬し、実際の管理操作は実装していない。

## 初回提出時の再現と結果

Linux、CPython 3.14.11（CI指定アーカイブをSHA-256照合）、uv 0.13.9、Node.js 24.24.0、npm 11.21.3、Docker Compose、PostgreSQL 18。既存の仮想環境の参照先がないため一時環境で uv sync --locked を実行。初回のBuildx書き込み制限は一時設定先を用意して解消。変更前の統合31件成功。

| 確認 | 実行 | 結果 |
| --- | --- | --- |
| 静的検査 | apps/api で uv run --locked に続けて ruff check .、ruff format --check .、mypy app migrations scripts tests | すべて成功 |
| 単体 | 同環境で pytest tests/unit -q --tb=no | 131件成功。TestClientのhttpx非推奨警告1件 |
| Web | npm --prefix apps/web run check、同 test:coverage | 成功、23件、行155/163（95.09%） |
| 契約 | ./scripts/check-runtime.sh、./scripts/check-contract.sh | 成功、公開OpenAPI・生成型差分なし |
| E2E | ./scripts/test-db.sh e2e | Chromium 8件成功 |
| 依存 | ./scripts/check-dependencies.sh | npm既知脆弱性0、Python 68件、スキップ0、既知脆弱性0 |
| 秘密情報 | BASE_SHAとHEAD_SHAを指定して ./scripts/check-secrets.sh | 実装コミットまでの履歴・差分・追跡ファイルで検出なし |
| 実DB | ./scripts/test-db.sh integration | 38件成功 |
| 合算 | ./scripts/test-db.sh coverage | 単体131件＋統合38件成功、行773/845（91.48%）。統合は重複集計しない |
| 障害 | ./scripts/test-db.sh fault | 3件成功 |

途中の合算168件成功後、サービスに書き込み境界を移し、対象行のロック試験を追加した際に合算の158番・統合の28番（同じ試験）が失敗。テスト専用テーブルに FOR UPDATE に必要な列更新権限を付け、再実行で成功。APIの本番権限には変更なし。

## 受入条件と引き継ぎ

- AC-01・11。既存認証の回帰とOrigin・CSRF、不正入力、ログ相関を確認。無効化、期限切れ、認証バージョン変更、セッション失効の各状態を先に確定させる試験では待機後401、書き込み0件。
- AC-02。全操作とロールの組み合わせ、未知の入力、例外、本人と他人の判定を検査。仮リソースで本人限定の明細・総数・ページ境界、秘匿404、管理操作403、例外時の取消を確認。
- ロール変更が先なら待機していた書き込みは401で未更新。書き込みが先なら1件確定後に降格し、2端末の旧セッションが失効。昇格・降格後の再ログインで新しい権限を確認。
- [全4回の独立レビュー概要](reviews/m1-06-summary.md)に指摘ごとの対応と最終判定を記録した。
- M2以降の実際の業務API・応答での情報制御、複数人のロック、最後のADMIN保護、貸出中の無効化防止は対象外。[M1-05の未検証事項](m1-05-verification.md#後続工程への引き継ぎ)は継続。総合検証は最終承認後の別工程。

## 人間による最終承認

2026-12-28、プロジェクト管理者は全4回の独立レビュー結果と[承認対象の必須 CI 7件の成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52148617511)を確認し、M1-06 の完了と [PR #9](https://github.com/AkiraMiyakoda/asset-registry/pull/9) のマージを承認した。承認対象は `eda9065fee5438700796f7b02694042390d196b6`。M106-01〜07 は全件 Resolved、第4回の新規指摘は0件。承認記録を追加した文書コミットにも同じ必須 CI を適用し、マージ前に PR の Checks で確認する。

[第3回指摘への対応](m1-06-review-03-response.md)後、第4回独立レビューで API 単体149件と実 PostgreSQL 統合61件の合計210件、Web 単体23件、Chromium E2E 8件が成功した。行カバレッジは API 91.38%、Web 95.09%。M106-07 の初期化に関する独立追加試験6件は合算件数とカバレッジに含めていない。

### 受容した検証上の制約

M106-05 の追加の失敗注入試験5種類は安全上の制限により未実施。各条件で期限切れ試験が異常を必ず検出できるかは未検証であり、成功件数には含めない。管理者はコードレビュー、通常回帰、実 PostgreSQL 統合試験と独立レビューの結果に基づいてこの制約を受容した。品質基準を維持しながらポートフォリオ全体の完成を優先し、追加修正と第5回独立レビューは不要と判断した。
