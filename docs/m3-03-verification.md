# M3-03 貸出返却画面・状態管理・貸出履歴の自己検証

2026-12-30 ｜ [Issue #31](https://github.com/AkiraMiyakoda/asset-registry/issues/31) ｜ [仕様 v0.1.0](specification.md) ｜ [M3-01 設計](m3-01-design.md) ｜ [M3-02 承認時点](m3-02-verification.md#人間による最終承認)

[PR #30](https://github.com/AkiraMiyakoda/asset-registry/pull/30) のマージと Issue #29 の完了を確認。着手時のローカル main・origin/main・GitHub main は `ae21655e8a459a05fa3d6a59b47d32613d973ed7` で一致し、作業ツリーはクリーン。管理者が着手を承認し、Codex が実装、試験、公開画像・記録の確認を担当。以下は初回提出時の記録。最終判定は[人間による最終承認](#人間による最終承認)を参照。

## 要求と設計の対応

|対象|実装と検証|
|---|---|
|FR-002・006〜009、UI-004、AC-02・05〜07|[資産詳細](../apps/web/src/features/assets/Assets.tsx)と[状態操作](../apps/web/src/features/assets/Loans.tsx)。ADMINは全状態の編集を維持。MEMBERは本人にだけ貸出・返却し、他人分の詳細は貸出中のみ。サーバーの認可は[ADR-0014](adr/0014-authorization.md)を継続|
|D-M3-03、NFR-004|[版予約](m3-01-design.md#終了用の版予約)を考慮して開始操作を制限。確認した版で1回送信。409時に詳細を再取得し、管理者の貸出競合では版上限を除き貸出可能なら候補を再取得。成功時も再読し、操作の選択・確認を初期化|
|D-M3-07・09、M301-02、NFR-006・011|[本人照合](m3-01-design.md#同名の貸出先の照合)。両ロールのアカウントで本人UUIDを表示。管理者が表示名と完全なUUIDで選び、不一致・照合不能なら中止。UUIDは資格情報に使わない。候補検索はメモリ内で、履歴や永続ストレージに残さない|
|FR-010、UI-006、AC-08関連|[ADR-0019](adr/0019-loan-api-audit.md)の権限別履歴。日本時間、返却有無、件数、詳細へのリンクを表示。[経路](../apps/web/src/features/assets/model.ts)は資産検索と分離し、ページ条件だけを同じ認証世代で復元|
|NFR-002・007・011|[要求制御](../apps/web/src/features/assets/useRequest.ts)は認証照合・Web Locksと画面世代を継承。用途別に中断を管理。送信後の結果不明は自動再送せず、版と詳細、貸出・返却なら履歴も再取得。UUID形式の要求IDがあれば調査用に表示。再読結果から自身の成功を推定しない|

## T4の確認範囲

- [Chromium](../apps/web/e2e/assets.spec.ts)で実APIと隔離PostgreSQLを使用。ADMINの本人・代理貸出、代理返却、MEMBER本人貸出・返却、他人の情報非開示、両ロールの本人UUIDと履歴範囲、戻る・進む・再読を確認。貸出、返却、メンテナンス、除籍後のダッシュボードから件数と絞込一覧を照合。メンテナンス終了と2状態からの除籍、除籍後の編集導線、375px幅、キーボードと取消フォーカスを確認。
- 同名の2人を1件ずつ表示し、別ページで選んだUUIDと確認表示、送信先、記録された借主を照合。取消時の貸出POSTは0件。候補選択後の無効化は[隔離試験用処理](../apps/api/tests/seed_e2e.py)で所有確認後、貸出のない試験用MEMBERだけを更新。実際の409と候補再取得を確認。管理APIは使用していない。
- 別タブでの旧版による状態操作・基本編集を拒否。再読後の明示操作を確認。同一利用者の再ログイン時に候補検索・選択を破棄。実履歴応答の配送を試験側で遅延させ、利用者切替後に旧情報が表示されないことを確認。
- 通信断はChromiumで上流転送前に1要求を遮断。サーバーでの確定後の応答消失を実証したものではない。[Web単体](../apps/web/src/features/assets/Assets.test.tsx)では通信例外、応答破損、503、401、403、二重送信、遅着、範囲外ページ、版上限等を模擬した。
- [貸出確認](images/m3-03-confirm.png)・[履歴](images/m3-03-loans.png)は実画面の架空データ。試験生成UUIDを含む。認証情報、実在の個人情報、試験用秘密情報が映っていないことを目視確認した。

## T5と回収

[操作台帳](../apps/web/e2e/fixture.ts)は画面の状態操作を転送前に登録し、ログイン本人、対象、要求本文、遷移前の状態と版、期待遷移、応答と要求IDを対応付ける。貸出は権限内履歴の対象有効行1件から貸出IDと借主を照合し、返却は台帳の有効貸出1件と結ぶ。直接APIは同じ関数を独立に呼び、画面経路と重複登録しない。直接準備は画面受入に算入しない。

4xxの拒否と確定、結果不明を分離し、不明時は通常回収を許可しない。模擬で上流に転送しない要求は別に計数。現存監査を期待値に追加しない。6表排他、OID、固定キー、用途別UUID、監査との双方向照合と原子的回収を継続。[既存保護試験](m3-02-review-01-response.md)を PYTHONOPTIMIZE=0 と 1 で実行し各68件成功（25.68秒、24.05秒）。所有不一致時の変更SQL発行0件・6表不変と途中失敗時の取消・再試行を区別した。専用Composeのコンテナ、ボリューム、ネットワーク、ローカルイメージの残存なし。

## ローカル実測

|試験|M3-02|M3-03|時間|
|---|---:|---:|---:|
|API単体|205|205|8.84秒|
|PostgreSQL統合|158|158|95.38秒|
|API合算|363|363|105.06秒|
|Web単体|79|107|1.48秒|
|Chromium E2E|22|30|84.50秒|
|重複除外|464|500|再実行・保護試験は加算しない|

API行95.10%（1,224/1,287）、Web行92.81%（594/640、従来92.67%）。最終実行の失敗・エラー・スキップ各0件。DB・E2Eは環境構築と回収を含む。固定ランタイム、Ruff・mypy、Web整形・Lint・型検査・ビルド、OpenAPI・生成型照合に合格。npm検出0、Python 68件で除外・検出0。API単体では既存のStarlette TestClientの非推奨警告が1件。依存変更なし。

実行した主なコマンド（各アプリのコマンドは該当ディレクトリで実行）。

```sh
scripts/check-runtime.sh
scripts/check-contract.sh
scripts/check-dependencies.sh
(cd apps/api && uv run --locked ruff check . && uv run --locked ruff format --check . && uv run --locked mypy app migrations scripts tests && uv run --locked pytest tests/unit -q --tb=no)
PYTHONOPTIMIZE=0 PYTEST_ADDOPTS='-k "test_store_guard or test_e2e_guard or test_joint_cleanup"' scripts/test-db.sh integration
PYTHONOPTIMIZE=1 PYTEST_ADDOPTS='-k "test_store_guard or test_e2e_guard or test_joint_cleanup"' scripts/test-db.sh integration
scripts/test-db.sh integration
scripts/test-db.sh coverage
npm --prefix apps/web run check
npm --prefix apps/web run test:coverage -- --reporter=default --reporter=junit --outputFile.junit=test-results/unit.xml
scripts/test-db.sh e2e
```

## 初回の問題と引継ぎ

初回Lintの全角空白と台帳共通化時の構文誤りを修正。Web単体初回は103件中8件失敗。即時再読時にReactが更新をまとめ、確認状態が残ったため操作部分を世代ごとに再生成した。一覧要求のクエリを考慮していなかった試験も修正した。試験追加後、個別107件成功でもJUnitに未処理例外1件を検出。再ログイン後の一覧要求に詳細を返すモックを修正し、一覧表示まで確認して2回連続で107件成功した。

独立レビューでは確認と送信の対応、世代切替と結果不明時の表示、試験の転送前登録と回収条件を重点確認する。支援技術の実読み上げ、人間の照合精度、実BFCache復元、12時間実経過、新規OS・実機・本番相当環境は未検証。M3-04総合判定、M3-06実管理APIとの競合、M4以降は対象外。[M302-03・04](reviews/m3-02-summary.md#受容条件と再評価)の前提は維持しM3-06で再評価する。M3-02の初回case-17とコミット例外補助検証の原因は未確定のまま。M106-05追加5種類は再実行・代替なし。M107-01とminimatch保守等の受容判断を維持する。

## 第1回独立レビュー後の再検証

上記は第1回対象 `cd45f14bc50b02abd033ff14f458b6ee49979b4c` の実績。管理者はM303-01〜03を必須修正に採用した。初回の送信前遮断と区別して、上流で確定後の応答遮断を追加検証した。[対応内容と再検証結果](m3-03-review-01-response.md)を参照。第2回独立レビューで全3件の解消を確認した。

## 人間による最終承認

2026-12-30、管理者は[第1回・第2回独立レビュー](reviews/m3-03-summary.md)の結果を確認し、[PR #32](https://github.com/AkiraMiyakoda/asset-registry/pull/32) の第2回対象 `760a2b64eabffdb943f330bd9cf3c100a3dea35c` でM3-03の完了を承認した。マージ判断は最終文書差分の確認と分ける。

第1回は通常回帰500件成功後にMedium 2件とLow 1件を検出した。第2回では M303-01（連続した結果不明時の履歴）、M303-02（応答日時）、M303-03（無効化前の対象確認）をそれぞれResolvedとした。新規指摘0件、残存必須修正0件で、第3回は不要と判断した。

### 承認時の品質実績

採択済みADRは19件。[承認対象CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52731839426)の必須7件が成功し、公開成果物4件の対象SHA・SHA-256・ZIPとJUnit明細・行数を確認した。独立回帰結果と一致した。

|通常回帰|成功件数|行カバレッジ|
|---|---:|---:|
|API単体205＋PostgreSQL統合165|370|95.10%（1,224/1,287）|
|Web単体|118|92.91%（603/649）|
|Chromium E2E|33|対象外|
|重複除外合計|521|失敗・エラー・スキップ各0件|

独立レビュー時に試験開始前のマイグレーション停止があった。読取権限調整後の再実行成功と区別する。通常・最適化の実DB保護試験各75件、日時検証関数の境界検証840,453入力、その他の追加独立検証と再実行を通常回帰に重複加算しない。品質ゲートは従来どおりAPI行80%、Web行70%とする。

### 応答消失の保証範囲

貸出と返却の双方で、実APIの確定後に上流HTTP 200を確認し、ブラウザへの配送を遮断した。各POST1回、成功監査各1件、自動再送0回。確認世代ごとに詳細と履歴を再取得し、旧応答を表示せず、返却済みの履歴を確認した。上流応答そのものの消失、実ネットワーク障害全般、永続的障害復旧は保証しない。年0000・閏秒と人間による本人UUID照合の正確性も保証外とする。

### 後続工程への引継ぎ

M3-04ではM3-1の一連の状態遷移、権限別の詳細・履歴、ダッシュボードと一覧の件数、競合・結果不明時の再確認を総合検証する。M3-03正式完了後に別途着手指示を受ける。

M106-05追加失敗注入5種類は受容済み・未実施、M107-01はAccepted・改善未実施。[M302-03・04](reviews/m3-02-summary.md#受容条件と再評価)はAccepted・改善未実施でM3-06に再評価する。minimatch保守の残存事項、M3-02の初回case-17とコミット例外補助検証の初回失敗原因未確定を維持する。実BFCache復元、セッション12時間実経過、新規OS、実機ブラウザ、支援技術による読み上げ、本番相当環境は未検証。
