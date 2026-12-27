# M2-04 ダッシュボードと M2 総合検証

2026-12-28、[Issue #23](https://github.com/AkiraMiyakoda/asset-registry/issues/23)。基準 main は `2d95c184b179854472ab66000d9534ef09cec7ac`。管理者が実装と自己検証を承認し、Codex が実施した。[M2-04 と M2 全体の最終承認](#人間による最終承認)を末尾に記録した。

## 要求と証跡

[仕様 v0.1.0](specification.md)、[設計判断 D-M2-01〜12](m2-01-design.md)、[ADR-0015](adr/0015-asset-model.md)、[ADR-0016](adr/0016-asset-api-audit.md)を基準とする。以下の試験は今回の通常回帰に含む。

| 要求・受入範囲 | 設計と実装 | 試験・自己検証の結果 | 未検証・引継ぎ |
| --- | --- | --- | --- |
| FR-004・006、UI-004・005、AC-03 | D-M2-01〜05、0003_assets、[資産 API](../apps/api/app/api/assets.py)、[フォーム](../apps/web/src/features/assets/AssetForm.tsx) | [実 DB](../apps/api/tests/integration/test_assets.py) の test_assets、test_concurrency、test_zero_row_update と [Chromium](../apps/web/e2e/assets.spec.ts) で登録、重複、入力制約、版競合、最新値での再編集を確認 | 貸出・返却・状態変更の操作は M3 |
| FR-005、UI-003、AC-04 | D-M2-06、一覧 API、[一覧と詳細](../apps/web/src/features/assets/Assets.tsx) | 同上および [Web 単体](../apps/web/src/features/assets/Assets.test.tsx) で検索・絞り込み・ページと履歴を確認 | 検索条件を使う CSV は M4 |
| FR-014、UI-002、AC-04 | D-M2-06・11、[集計 API](../apps/api/app/api/dashboard.py)、[概況画面](../apps/web/src/features/assets/Dashboard.tsx) | [契約と件数検査](../apps/api/tests/unit/test_dashboard.py)、test_dashboard_snapshot、Web 単体と Chromium。実 DB で 0〜5件、全4状態の和と各一覧を照合 | 実業務の状態遷移後は M3 |
| FR-002、AC-02・11 部分 | D-M2-07〜09・11、既存の認可、[要求制御](../apps/web/src/features/assets/useRequest.ts) | test_dashboard_rejects_missing_and_revoked_sessions と認証・資産回帰。両ロールの閲覧、ADMIN のみの登録・編集、CSRF、試行制限、ログ秘匿、利用者切替を確認 | 他人の貸出履歴、ユーザー管理、将来の API・画面の権限と漏洩対策は各実装時 |
| FR-011、AC-08 部分 | D-M2-10、資産 API の変更と監査を同時に確定 | test_final_recheck_and_audit_rollback と集計試験。登録5回・訂正1回で監査6件、参照では増えない | 貸出・返却・状態変更・ユーザー管理は M3、監査閲覧・CSV は M4 |

D-M2-12 の工程別に、[M2-01 設計](reviews/m2-01-summary.md)、[M2-02 API](reviews/m2-02-summary.md)、[M2-03 Web](reviews/m2-03-summary.md) はそれぞれ第2回独立レビューで4件解消、管理者承認済み。M2-01 の判定は設計に限る。[API 実測](m2-02-verification.md)と[画面実測](m2-03-verification.md)を引き継ぎ、今回追加した集計と既存機能の接続を重点確認した。[M2-04 の第1回独立レビュー](reviews/m2-04-summary.md)では必須修正0件。

## 集計と画面の確認

- `GET /api/v1/dashboard`（getDashboard）は DASHBOARD 権限と authorized_read の終了時確認を使用。資産を読む SQL が1文で COUNT が5個、FILTER が4個であることを観測した。DashboardResponse は非負の厳格な整数、全キーと合計一致を検査する。整合性の単位は1応答であり、別要求の間に更新があれば一覧と差が生じ得る。
- 排他利用する隔離 PostgreSQL で空から順に登録し、試験用接続で状態を設定した。AVAILABLE、ON_LOAN、MAINTENANCE、RETIRED が最終的に各1・1・1・2件。除籍済みの基本情報訂正でも内訳は不変。更新のない間に両ロールで全件・状態別一覧の total と一致した。未認証・ログアウト済みは401。要求 ID、no-store、構造化ログの項目と識別子の非開示を確認した。
- 既定を `#/dashboard` とし、既存の Web Locks、本人確認、履歴の session_epoch 照合と遅着応答破棄を再利用。実 Chromium で空と利用可能6件を表示し、総数・各状態から検索語とカテゴリを引き継がず、該当状態のみまたは条件なし、1ページ目・20件となる実要求を観測した。戻る・進む・再読込・直接 URL、利用者切替時の旧応答破棄も確認した。遅延は応答の受け渡しを試験側で保留した。
- 読込中・0件・失効・失敗と再試行を区別した。375 CSS px 幅、見出しフォーカス、Tab・Enter 操作を確認。CSS 色の相対輝度による比は白と総数背景が約6.41、濃色文字と白が14.27、状態ラベルが6.76〜6.90、フォーカスとページ背景が4.53。画面例は隔離した架空データで撮影した。

## ローカル回帰

| 試験 | M2-03 | 今回成功 | 増分 |
| --- | ---: | ---: | --- |
| API 単体 | 181 | 188 | 契約と不正な件数7件 |
| PostgreSQL 統合 | 87 | 89 | 集計整合性と認証拒否2件 |
| API 合算 | 268 | 277 | 単体と統合の再実行 |
| Web 単体 | 68 | 79 | 遷移・表示・再試行・失効・遅着など11件 |
| Chromium E2E | 18 | 21 | 一覧との連携、通信失敗と再試行、旧応答の破棄3件 |
| 重複除外 | 354 | 377 | 合算の重複を除き23件増 |

- API は apps/api の `uv run --locked pytest tests/unit` と、ルートの `./scripts/test-db.sh` の integration・coverage・e2e を使用。API 行は92.99%から94.63%（1,023/1,081）。[基準 main の成果物](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52183469062)と比べ、dashboard.py が23/23行増え、契約試験で OpenAPI を生成する main.py は44/61から63/64になった。
- `npm --prefix apps/web run test:coverage` の Web 行は92.46%から92.67%（481/519）。概況表示と遷移の追加で対象・通過とも15行増。API 80%、Web 70%の下限を維持した。
- 固定ランタイム確認、Ruff 整形・Lint、mypy、Web の整形・Lint・型検査・ビルド、契約再生成照合に成功。OpenAPI は追加パスと DashboardResponse・StatusCounts を除くと基準と一致し、生成型も追加のみ。依存監査で既知の脆弱性検出は npm・Python とも0件。CI の確定結果と公開成果物の照合は PR #24 に記録した。
- [1万資産の SQL 予備測定](m2-04-performance.md)は試験件数に含めない。集計の p95 は0.703 ms。HTTP 性能の合否判定は M5 に残す。

## 検証の限界とレビュー観点

専用 DB の排他利用、所有確認と一括回収が前提。独立レビューでは単一 SQL、欠落状態のゼロ、旧条件の非送信、認証切替、試験データ保護、計測の限界を重点確認事項とした。送信済み要求の取消しやブラウザ全履歴の消去は保証しない。

503・通信断は模擬。実 BFCache 復元、12時間の実経過、新規 OS、実機、支援技術、全面的なアクセシビリティ監査、本番相当 HTTPS・複数ワーカー・長時間負荷は未確認。M106-05 の追加失敗注入5種類は受容済み・未実施で、再実行や代替実行はしていない。M107-01 は Accepted のまま改善未実施。

## 人間による最終承認

2026-12-28、プロジェクト管理者は [PR #24](https://github.com/AkiraMiyakoda/asset-registry/pull/24) の `be375f4b464746e72c95527af525ea766d4d091d` に対する[第1回独立レビューと M2 総合判定](reviews/m2-04-summary.md)を確認し、M2-04 と M2 全体の完了を承認した。必須修正0件。M204-01 は Low の文書改善として採用し、製品修正と第2回独立レビューは不要と判断した。担当者が[統計情報の記述](m2-04-performance.md#測定後のデータと統計情報)を訂正・確認した。修正後の独立判定はない。

| 工程 | 成果と承認記録 | 完了条件との対応 |
| --- | --- | --- |
| M2-01 | [設計と ADR-0015・0016 の採択](m2-01-design.md#人間による最終承認) | M2-1 のモデル・権限・契約、M2-2 の集計設計 |
| M2-02 | [DB・資産 API・業務監査](m2-02-verification.md#人間による最終承認) | M2-1 の一意性、入力、版競合、検索順序、監査との原子性 |
| M2-03 | [資産管理画面](m2-03-verification.md#人間による最終承認) | M2-1 の登録・一覧・詳細・編集、検索とページ切替、競合時の再編集 |
| M2-04 | [集計・一覧遷移と M2 総合検証](#要求と証跡) | M2-2 の除籍を含む総数・4状態の整合、一覧連携、M2-1 の通常回帰 |

[開発計画](development-plan.md) M2-1・M2-2 と[仕様第15節](specification.md)の M2 完了条件を満たした。基本操作は仕様で許可した登録・参照・編集を対象とし、物理削除は禁止のまま。AC-03・04 を確認し、AC-02・08・11 は上表と要求対応表の実装済み範囲に限る。

採択済み ADR 16件。独立実測は API 単体188件・統合89件（合算277件）、Web 単体79件、Chromium 21件で計377件成功。API 行94.63%（1,023/1,081）、Web 行92.67%（481/519）、必須 CI 7/7成功。追加独立検証、性能測定、再実行は合計に含めない。

管理者は既存の未検証事項と残存リスクを受容した。M3 で実際の貸出・返却・状態遷移後の集計、M4 で監査閲覧と CSV を検証する。M5 で本番相当 HTTPS、長時間負荷、バックアップ・復元演習、資産1万件・監査ログ10万件・20同時利用相当での一覧・検索 API の p95 暫定目標500 ms 以下を評価する。
