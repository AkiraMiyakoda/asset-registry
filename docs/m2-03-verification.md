# M2-03 資産管理画面の自己検証

2026-12-28 • [Issue #21](https://github.com/AkiraMiyakoda/asset-registry/issues/21) • 基準 main `6fca605bca72fc9f6e771163c562e6c936e39e80`。独立レビュー・管理者承認待ち。

## 要求と確認内容

[仕様 v0.1.0](specification.md)・[画面設計](m2-01-design.md)・[ADR-0015](adr/0015-asset-model.md)・[ADR-0016](adr/0016-asset-api-audit.md) に従い、[既存 API](openapi.json) と生成型をそのまま利用した。製品 API、DB、依存、品質ゲートは変更していない。

| 対象 | 実装と検証 |
| --- | --- |
| FR-002、AC-02 の資産操作 | 両ロールで一覧・詳細を参照。MEMBER には登録・編集リンクを表示せず、直接 URL でもフォームを開かない。API の認可は M2-02 の統合試験で回帰確認 |
| FR-005、UI-003、AC-04 の検索部分 | ログイン後の `#/assets` で23件からキーワード・カテゴリ・状態を組み合わせて2ページ目へ。再読み込み・詳細からの戻る・進むと実要求を照合。単体で範囲外からの復帰・通信失敗も確認 |
| FR-004・006、UI-004・005、AC-03 | ADMIN が登録、詳細、訂正。2タブで同じ版を開き、後発の競合時は比較・再編集・再保存を明示的に実行。単体で4状態の編集、管理番号固定、重複、変更項目と明示 NULL、項目別エラー、二重送信防止、版上限、結果不明時の再確認を検査 |
| M201-04・入力境界 | Python の空白規則と U+001C・0085・FEFF・3000、全角、内部空白、NUL、孤立サロゲート、コードポイント数、備考改行を確認。版は JSON デコード後の正の安全整数に限定 |
| M201-01、AC-11 のセッション境界 | `#/account` に本人情報を集約。Web Lock 内で /me → /csrf → /me と履歴を照合。複数タブの別人への交代・同一人の再ログインで旧条件の非送信を確認。単体で識別子欠落、本人確認中の不一致、失効後の遅着、下書き破棄を検査 |
| 操作性 | 375 CSS px でページ全体の横あふれがなく表内だけが横スクロールすること、Enter・Tab と見出しへのフォーカスを Chromium で確認。単体で入力エラーの関連付けとフォーカスを検査 |

## 試験の境界

- [Web 単体](../apps/web/src/features/assets/Assets.test.tsx) は通信とロックを模擬。[Chromium](../apps/web/e2e/assets.spec.ts) は実 API・専用 PostgreSQL を利用し、履歴復元の前後で一覧要求を観測した。通知の取り逃しは一方のタブで BroadcastChannel を無効にし、別タブの実ロック待ち中に履歴を再移動した。
- 通常の戻る・進む・再読み込みは実操作。BFCache は persisted 付き pagehide / pageshow を発火し、実応答の JSON 引き渡しを遅らせた。ブラウザ自身による BFCache 採用は未確認。画面と通信の世代を区別し、古い結果を採用しない。送信済みのサーバー処理の取消や全履歴の消去は保証しない。検索条件はブラウザー履歴に残るため機密情報を含めない。
- [試験データの準備・回収](../apps/api/tests/seed_e2e.py)は排他的な空の試験環境が前提。正常回収は実 DB、所有者・管理番号・監査不一致時の削除前停止は[模擬接続](../apps/api/tests/unit/test_seed_e2e_guard.py)で確認。独立レビューではこの境界、認証切替、競合後の入力保持、応答遅延を重点確認する。
- 実機、Safari、支援技術での読み上げ、本番 HTTPS・長時間負荷は未検証。M106-05 の追加5試験は受容済み・未実施、M107-01 は Accepted・改善未実施。12時間の実経過も未検証。集計は M2-04、貸出・状態変更・利用者管理は M3、監査閲覧・CSV は M4 に残る。AC-02・04・11 全体の完了判定は行わない。

## 表示例

隔離環境で撮影した架空の管理者・資産のみを含む。表示内容を目視し、実在の個人情報、鍵、Cookie、セッション情報を含まないことを確認した。

![一覧の検索条件と結果の先頭部分](images/m2-03-assets.png)

![資産詳細と日本時間の登録・更新日時](images/m2-03-detail.png)

## ローカル実測

| 実行 | 結果 |
| --- | --- |
| apps/api で `uv run --locked pytest tests/unit -q --tb=no` | 175件成功（+5）。Starlette TestClient の httpx 非推奨警告1件 |
| `./scripts/test-db.sh coverage` | 上記と PostgreSQL 統合80件の合計255件成功、86.80秒、API 行92.99%（981/1,055） |
| `npm --prefix apps/web run test:coverage` | 63件成功（+36）、Web 行92.32%（457/495）。M2-02 の96.31%から3.99ポイント低下。基準70%以上 |
| `./scripts/test-db.sh e2e` | 既存9件と資産6件の計15件成功、55.81秒 |
| 固定ランタイム・契約照合・依存監査 | scripts の check-runtime、check-contract、check-dependencies が成功。OpenAPI・生成型に差分なし、npm と Python 68依存（除外0）で既知の脆弱性検出なし |
| 静的検査 | Ruff 整形・Lint、mypy、Web の npm run check（Prettier・ESLint・型検査・ビルド）が成功 |

[前工程](m2-02-verification.md)の286件から47件増え、重複除外後333件。初回の状態選択欄の特定と、ブラウザーで中断した要求の再開を試みた試験が失敗した。ロールと名前を使う選択、実ロックと応答引き渡しによる待機に改めた。Web 単体の曖昧な要素指定と静的検査の指摘も修正し再実行した。秘密情報検査と必須 CI の最終結果は [Issue #21](https://github.com/AkiraMiyakoda/asset-registry/issues/21) に紐づく PR の対象コミットで確認する。
