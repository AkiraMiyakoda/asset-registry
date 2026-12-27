# M1-07 認証・認可の総合検証

2026-12-28、[Issue #11](https://github.com/AkiraMiyakoda/asset-registry/issues/11)。基準 main は `0840decc8d7fc3cb5c5c2c7195f1044f7c830d97`。管理者が調査後の計画とドラフト PR 提出までを承認し、Codex で対応関係の調査、試験補完と自己検証を実施。[人間による最終承認](#人間による最終承認)は同日。

## 要求と既存試験

[仕様 v0.1.0](specification.md) 第4.1・5.1・9・11節、[認証の運用値](adr/0013-auth-operation.md)、[認可の適用条件](adr/0014-authorization.md)、[OpenAPI](openapi.json) を参照。表中の統合試験名は [test_auth.py](../apps/api/tests/integration/test_auth.py) の `test_` を省略したもの。実 DB に接続する TestClient、サービス直接呼び出し、実コンテナへの HTTP を使い分ける。

| 要求・受入範囲 | 再利用した試験と条件 | 補完 |
| --- | --- | --- |
| FR-001、NFR-001、AC-01 | `validation_and_blind_credentials` で未知・誤入力の401、`disabled_and_expired_session_behavior` で無効化後の拒否、`two_sessions_change_password_and_logout` で二重ログイン409と失効 | T07-02・04 |
| FR-015、NFR-001、AC-01 | `two_sessions_change_password_and_logout` で両端末失効、旧・新パスワード判定。`simultaneous_password_changes_commit_once` と `old_login_snapshot_cannot_issue_session_after_password_change` で競合を同期して確認 | T07-01・03・06 |
| FR-002、NFR-002、AC-01・02・11 | [権限単体](../apps/api/tests/unit/test_authorization.py) の `test_matrix` で22操作×2ロール、本人・他人・対象なしを確認。未知の入力や例外では許可しない | T07-03・05 |
| FR-002、NFR-002、AC-02 | `protected_http_boundary` で隔離ルートの401・403、他人の履歴と不存在の404、本人限定の件数とページ、例外時取消、再ログイン後の権限を検査 | 既存を維持 |
| FR-002、NFR-001・002、AC-01・02 | `mutation_wins_before_authorization`、`authorized_write_wins_then_all_devices_revoked`、`protected_read_order`、`parallel_readers_and_release`、`expiry_during_resource_wait` で競合順序、待機、失効、解放を確認。管理操作は試験内で模擬 | 既存を維持 |
| NFR-003・011、AC-11 | `atomic_reservation_and_audit_privileges`、`parallel_capacity_and_expiry`、`retry_after_tracks_latest_active_window` で試行枠と期限を検査。Origin・Referer、[Cookie 設定](../apps/api/tests/unit/test_auth_security.py)、`container_auth_errors_have_safe_correlated_logs` の実 HTTP・ログ相関を再利用 | T07-01・05 |
| UI-001・010、FR-001・015、AC-01 | [Web 単体](../apps/web/src/features/auth/AuthPanel.test.tsx) で通信を模擬し、認証エラー、タイムアウト、再確認を検査。[Chromium](../apps/web/e2e/auth.spec.ts) で ADMIN の変更、別端末の失効、タブ間の通知、古い操作・応答の排除、ログアウト結果不明時の再送防止を確認 | T07-03・06 |

## 補完した条件

| ID | 試験・レベル | 追加理由と期待値 |
| --- | --- | --- |
| T07-01 | `rejected_password_change_preserves_account`、実 DB | 現在値の誤りと変更なしの422を区別。ハッシュ・認証版と2端末の本人状態を維持し、成功監査なし、本人と要求 ID が一致する失敗監査1件。試行枠の予約は許容する。 |
| T07-02 | `logout_revokes_only_current_session`、実 DB | Cookie 削除だけではサーバーの失効を証明できない。ログアウト前に有効だった値で401を確認し、別端末では同じ本人を取得できることを検査する。 |
| T07-03 | `a member can change their own password and sign in again`、実 Chromium | 既存の利用者切り替えに加え、MEMBER がフォームでログインし再読込、本人変更、新しい値での再認証、ログアウトまで進む。既存 ADMIN 試験にも表示名とロールの照合を追加。 |
| T07-04 | `absolute_session_expiry`、実 DB | 待機中の期限切れとは別に、作成から12時間という絶対期限を確認。ログイン応答と DB を突き合わせ、CSRF 取得・本人参照後も期限が変わらないことを検査する。 |
| T07-05 | `authentication_and_csrf_required_for_password_change`、実 DB | 未認証での CSRF 取得・ログアウト・変更は401。本人変更はログイン済みでも CSRF なしなら403、正規の要求は204。既存の別端末 CSRF と不正 Origin の試験を補う。 |
| T07-06 | `test_password_lengths_in_unicode_code_points` と Web の `counts Unicode code points`、単体 | 同じ文字列で API 入力モデルとログインフォームの境界を比較。補助平面の文字を使い、11・129文字は拒否、12・128文字は入力検証を通過。Web は送信有無を確認し、認証成否と区別する。 |

## ローカル自己検証

Linux、Python 3.14.11、uv 0.13.9、Node.js 24.24.0、npm 11.21.3。リポジトリ内の仮想環境は参照先がないため、既存の固定版環境を `UV_PROJECT_ENVIRONMENT` で指定した。`./scripts/check-runtime.sh` 成功、apps/api の `uv sync --locked --check` で依存変更不要。変更前の実測は API 合算210件、784/858行（91.38%）、70.29秒と Chromium 8件、34.59秒。単体の変更前件数は M1-06 の記録値。

| 補完後の検査 | 実行 | 結果 |
| --- | --- | --- |
| API 静的検査 | apps/api で `uv run --locked` に続けて `ruff check .`、`ruff format --check .`、`mypy app migrations scripts tests` | 初回 Ruff の import 順序を修正後、全件成功。整形・型検査各38ファイル |
| API 単体 | 同環境で `pytest tests/unit -q --tb=no` | 153件成功（追加4件）、pytest 7.33秒。TestClient の httpx 非推奨警告1件 |
| 実 PostgreSQL | `./scripts/test-db.sh integration` | 66件成功（追加5件）、67.20秒 |
| API 合算 | `./scripts/test-db.sh coverage` | 219件成功、789/858行（91.96%）、73.87秒。上記の再実行分は加算しない |
| Web | `npm --prefix apps/web run check` と同 `test:coverage` | 整形・Lint・型検査・ビルド成功。27件成功（追加4件）、157/163行（96.31%）、Vitest 0.65秒、両コマンド合計4.27秒 |
| Chromium | `./scripts/test-db.sh e2e` | 9件成功（追加1件）、34.80秒。認証7件、ヘルスチェック2件 |
| 契約・依存 | `./scripts/check-contract.sh`、`./scripts/check-dependencies.sh` | OpenAPI・生成型一致。npm・Python とも既知の脆弱性検出0、Python 68件、除外0。pip のキャッシュ無効警告あり |

DB スクリプトは起動・回収を含む経過時間。並行実行やキャッシュの影響があるため、前後差を追加試験だけのコストとはみなさない。合算・統合・E2E の公開用 JUnit は失敗・エラー・スキップ各0、宣言件数と匿名化した明細の一致を確認。API の行数を XML 明細から再集計した。変更前後の Compose 計5プロジェクトについてコンテナ・ネットワーク・ボリューム・ローカルイメージの残存なし。コミットに対する秘密情報検査と必須 CI、公開成果物の確認結果は PR に記録する。

## 評価範囲と引継ぎ

- AC-01 の実装済み経路を自己検証した。AC-02・11 は現在の認証 API、共通認可基盤と隔離試験の範囲に限る。仮ルートは公開 API に含めない。
- [M1-06 で受容した制約](m1-06-verification.md#受容した検証上の制約)を継承する。M106-05 の失敗注入5種類は実行も代替もせず未検証。T07-04 は発行・参照時の期限を照合し、12時間の実時間経過は測定していない。
- M1-08 以降は別途指示を待つ。M2 で実資産 API の項目非開示、M3 で貸出・履歴・管理操作と最後の ADMIN 保護、M4 で監査・CSV の実権限を確認する。[M1-05 の引継ぎ](m1-05-verification.md#後続工程への引き継ぎ)にある本番相当 HTTPS、プロキシ、実機、長時間負荷等は今回未検証。

## 人間による最終承認

2026-12-28、プロジェクト管理者は [PR #12](https://github.com/AkiraMiyakoda/asset-registry/pull/12) の `77527b1f9efafc9c3f997c78bce3b4a3b166ad31` に対する[第1回独立レビュー](reviews/m1-07-summary.md)と[必須 CI 7件の成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52153198510)を確認し、M1-07 の完了とマージを承認した。Critical・High・Medium は各0件、Low は1件。必須修正は0件で、第2回独立レビューは不要と判断した。承認記録の追加後もマージ前に同じ必須 CI を確認する。

### M107-01（Low）Accepted

T07-04 は DB に保存された作成時刻から有効期限までの差が12時間であること、API の期限表示との一致、参照後も期限が延長されないことを確認する。作成時刻そのものがログイン時点に対応するかは独立に検証していない。現行製品は DB 時刻を使用しており、不具合は確認されなかった。

管理者はこの試験上の制約を受容した。**改善は未実施**。将来のテスト保守時に、ログイン直前と直後に取得した DB 時刻の範囲にセッション作成時刻が収まることを確認する試験の追加を検討する。M106-05 の未実施5種類と12時間の実時間経過は引き続き未検証とする。
