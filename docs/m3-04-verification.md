# M3-04 貸出・返却・状態変更と追跡の総合検証

2026-12-30 ｜ [Issue #33](https://github.com/AkiraMiyakoda/asset-registry/issues/33) ｜ [仕様 v0.1.0](specification.md)

基準は `ccf0ae276a115c01bf0d4651b1d6db052dfa8658`。[PR #32](https://github.com/AkiraMiyakoda/asset-registry/pull/32)のマージ、Issue #31のCompleted、[mainのCI 7/7](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52738999661)、ローカルmain・origin/main・GitHub mainの一致と変更なしを確認。検証用の試験と文書だけを変更した。検証コミットとCI実行番号は循環参照を避けてドラフトPRに記録する。

第1回提出時の通常回帰525件と初回失敗記録を保持する。以下の時刻・開示判定は[第1回指摘対応](m3-04-review-01-response.md)に従って更新した。修正後の件数と確認範囲は同記録を参照。

## 採択済みの根拠と今回の差分

- [M3-01設計と承認](m3-01-design.md#人間による最終承認)のD-M3-01〜10とT1〜T6を判定基準とした。[指摘対応](m3-01-review-01-response.md)・[独立レビュー](reviews/m3-01-summary.md)の固定キーと本人照合を継承。
- [M3-02承認](m3-02-verification.md#人間による最終承認)のAPI・DB試験、[操作台帳の修正](m3-02-review-01-response.md)と[独立レビュー](reviews/m3-02-summary.md)の保証条件を再利用。製品の処理順と過去の独立再現は既存証跡、下記の自動試験は今回再実行した。
- [M3-03承認](m3-03-verification.md#人間による最終承認)の521件を基準に、[指摘対応](m3-03-review-01-response.md)の3件を回帰確認。[独立レビュー](reviews/m3-03-summary.md)の日時関数840,453入力は既存証跡であり、今回の実行件数に含めない。
- 新規に[画面試験](../apps/web/e2e/assets.spec.ts)2件と[読取専用のDB照合](../apps/api/tests/inspect_e2e.py)、[実DB統合試験](../apps/api/tests/integration/test_loans.py)2件を追加。既存の連続応答遮断試験に両操作後の集計・一覧確認を追加した。既存試験の削除はない。

## 要求と受入条件

表の判断番号はD-M3の末尾。判定はM3-1の対象に限る。

|要求・受入条件|判断・ADR|実装・試験と自己評価|
|---|---|---|
|FR-002、NFR-002、AC-02・11関連|04・05・07、0014・0018・0019|[認証](../apps/api/app/auth/service.py)・[貸出API](../apps/api/app/api/loans.py)。test_policy、test_member_edges_and_broken_stateで本人条件と権限外403、有効候補のID・表示名限定を確認。最後のADMIN保護は未評価|
|FR-006、UI-004、AC-04関連|02・03・09、0015〜0017|[編集](../apps/api/app/api/assets.py)・[詳細](../apps/web/src/features/assets/Assets.tsx)。test_edit_across_real_transitionsで4状態の訂正と集計不変、状態混入422、同版無変更を確認|
|FR-007、AC-05・06|01〜05、0017・0018|[移行](../apps/api/migrations/versions/0004_loans.py)と貸出API。test_loan_schema、test_serializationと画面試験で有効1件、同時貸出1件成功・後続409を確認|
|FR-008・009、AC-07|01〜04・06、0017〜0019|[状態操作](../apps/web/src/features/assets/Loans.tsx)、test_edges、test_prior_loan_replaced。返却で有効0件、履歴保持、禁止遷移と別貸出への古い返却を拒否|
|FR-010、UI-006、NFR-011|05〜07・09、0014・0019|同画面とtest_other_loans_do_not_move_member_pages。本人の返却済み2件と他人の現在貸出1件が同じ資産に共存。管理者は3件、本人は2件。下記の非開示を確認|
|FR-011、NFR-004・007、AC-08関連|02・04・08、0016〜0019|test_atomicity、[監査照合](../apps/api/tests/loan_guard.py)。登録・編集・状態操作の追跡と監査失敗時の取消を確認。ユーザー管理・CSV監査、監査閲覧は対象外|
|FR-014、AC-04|02・06・09、0015・0016・0019|[集計API](../apps/api/app/api/dashboard.py)・[画面](../apps/web/src/features/assets/Dashboard.tsx)。test_dashboard_snapshot、既存の検索・ページ切替と下表の両ロールの実測が一致|
|NFR-003・006〜009・011、AC-11関連|06・09・10、0006〜0009・0013・0014|[入力](../apps/api/tests/unit/test_loan_inputs.py)、認証制限、CSRF・Origin、[ログ](../apps/api/tests/integration/test_asset_logs.py)、キーボード・375px・フォーカス、隔離・契約・品質を回帰確認。実支援技術は未検証|

## 6遷移の横断照合

独立した2シナリオで各1資産をAPIで準備。登録は画面操作の件数に含めない。状態操作はすべて実Chromiumから実API・隔離PostgreSQLへ送信した。表の件数順は利用可能、貸出中、メンテナンス中、除籍済み。各組の初期値は版1、(1,0,0,0)、履歴なし。返却後は返却済み1件を最後まで保持した。

|組|操作と実行者|状態|版|操作後の件数|有効貸出|
|---|---|---|---|---|---:|
|A|本人貸出 MEMBER|AVAILABLE → ON_LOAN|1→2|(0,1,0,0)|1|
|A|代理返却 ADMIN|ON_LOAN → AVAILABLE|2→3|(1,0,0,0)|0|
|A|開始 ADMIN|AVAILABLE → MAINTENANCE|3→4|(0,0,1,0)|0|
|A|終了 ADMIN|MAINTENANCE → AVAILABLE|4→5|(1,0,0,0)|0|
|A|除籍 ADMIN|AVAILABLE → RETIRED|5→6|(0,0,0,1)|0|
|B|開始 ADMIN|AVAILABLE → MAINTENANCE|1→2|(0,0,1,0)|0|
|B|除籍 ADMIN|MAINTENANCE → RETIRED|2→3|(0,0,0,1)|0|

開始を2組で実行したため6種類・7操作。直前の観測を次操作の前値とし、初期2回を含む9時点で他の業務書込みを止めた。期待値は試験で定めた遷移先と固定の総数1から構成。両ロールの別ブラウザコンテキストで詳細・履歴のAPIと画面、集計APIと画面の総数・4状態、各ボタンからの一覧要求の絞り込み条件・total・対象ID・状態・空表示を照合した。遷移元−1、先＋1、他2状態不変、総数と内訳合計は1。別要求の間に他の更新があれば同一時点は保証しない。

各POSTの期待版と200応答のID・状態・版＋1・更新日時の必須性と保存値との一致を検査。別接続のREAD ONLY・REPEATABLE READでDBのGROUP BY、資産版・更新日時と履歴の貸出ID・貸出日時・返却日時を照合した。台帳は[画面POSTの転送前登録](../apps/web/e2e/fixture.ts)と確定応答の要求ID、認証本人、選択先、履歴から独立に確定し、DBから補完しない。asset.checked_out、asset.returned、asset.maintenance_started、asset.maintenance_ended、asset.retiredを対象ID・実行者・要求ID・前後状態と版・貸出時と返却時のloan_idで双方向照合。登録監査は初期状態と版で確認し、以降は前後版の連続性で識別する。更新日時の一意性や監査時刻との前後関係は要求しない。貸出と返却の間には返却日時≧貸出日時を適用する。変更ごとに成功監査1件。明細に自由入力や秘密を含めない。読取検査は回収の代替にしない。

## 競合と失敗時の判定

[競合表](m3-01-design.md)第5節の番号と[統合試験](../apps/api/tests/integration/test_loans.py)を対応付けた。Uは関係利用者、Aは資産、Lは有効貸出。watchが対象表のFOR UPDATE実行直前に物理接続PIDを取得し、prove_waitが別接続から[pg_blocking_pidsの照合](../apps/api/tests/integration/test_assets.py)を行う。保持者・待機者・観測者は相異なり、無関係な組は不一致。実行ごとのPID値は公開しない。

|競合表|再実行した試験と観測|
|---|---|
|1・2・7|test_serializationで別ADMINの同時貸出はA、同一貸出の返却はUで待機。先行200、後続409、版は1増加|
|3・4・5・6|貸出対開始、貸出対除籍、編集対貸出は両順序、返却先行対旧版貸出もAで待機し後続409。test_prior_loan_replacedで先読み後の貸出差替えは現行版を指定しても409|
|8|相互代理貸出は共通Uで直列化。異なる資産で双方200|
|9|test_wait_recheckでU待機中の失効・ロール変更は401、借主無効は409、A・Lで期限到達は401。test_revocation_after_businessで業務先行も確認|
|10・11|test_atomicityで貸出・返却の監査後例外503、最終再確認401、更新0件409。別接続で資産・貸出・監査不変、プール返却と正常再試行を確認。A待機タイムアウト503後もNOWAITで再取得|

T1・T2ではtest_boundariesで安全整数上限LのL−2・L−1・Lを比較。貸出・開始と継続中の訂正は終了用1版を残し、最後の版は返却・終了・許可された除籍で使用可能。test_edgesで二重貸出・返却、貸出中の開始と除籍、整備中の貸出、自己遷移・除籍後の操作を拒否し、別接続の全列比較で版・日時・貸出・成功監査を含め不変。[スキーマ試験](../apps/api/tests/integration/test_asset_schema.py)で移行、権限、部分一意索引、監査制約も回帰確認した。

## 本人性と結果不明

- test_other_loans_do_not_move_member_pagesでは他人の貸出前・貸出中・返却後で本人の1件ずつの第1〜3ページと範囲外の空ページ、page=0の422本文（毎回異なる要求IDを除く）を比較した。対象を貸出ID・資産ID・借主・未返却条件で特定。新旧・同時刻の大小4条件で他人のID・表示名を非開示とし、日時は本人の正規明細・資産列に照合する。test_policyで投影SQLも検査した。
- T4ではADMIN本人・代理、MEMBER本人の貸出と返却、別ページの同名候補を完全なUUIDで選択、照合不能時の取消で送信0件、選択後の隔離データ無効化で409を回帰確認。本人以外の借主情報と返却ボタンを表示しない。利用者切替、同一利用者再ログイン、別タブ競合、ログアウト・失効と[要求世代](../apps/web/src/features/assets/useRequest.ts)は既存Web単体・E2Eの範囲で確認した。
- M303-01は貸出と明示返却の各上流HTTP 200確認後にブラウザ配送を遮断。POST・成功監査は各1回、自動再送0、版2→3。旧履歴を再表示せず返却済みを取得。貸出後は元画面を維持して別タブで、返却後は元タブで集計と全フィルターを照合。現在状態だけで自身の成功を断定しない。送信前遮断とM303-02の不正日時は模擬応答を使う別試験。
- T5は[6表保護](../apps/api/tests/integration/test_store_guard.py)と[回収検査](../apps/api/tests/integration/test_e2e_guard.py)を継承。専用Compose識別、固定順排他、OID・所有者、共通枠全行中1件とbytes(32)、用途別UUID、確定操作と監査の対応を維持。M303-03を含む所有不一致時の変更SQL発行0件・6表不変と、途中例外時の全取消・再試行を区別した。新しい観測は読取専用で初期化・変更・回収の経路を増やさない。

## T6 再現手順と品質（第1回提出時）

Node.js 24.24.0、npm 11.21.3、uv 0.13.9、Python 3.14.11。端末既定のnpm・uvでは最初のランタイム照合が停止したため、リポジトリ外の一時PATHに指定版を用意して再確認。Chromiumは固定Playwrightの対応版を一時キャッシュで使用。以下はリポジトリルートからの手順。

```sh
scripts/check-runtime.sh
PYTHONOPTIMIZE=0 PYTEST_ADDOPTS='-k "test_store_guard or test_e2e_guard or test_joint_cleanup"' scripts/test-db.sh integration
PYTHONOPTIMIZE=1 PYTEST_ADDOPTS='-k "test_store_guard or test_e2e_guard or test_joint_cleanup"' scripts/test-db.sh integration
(cd apps/api && uv run --locked ruff check . && uv run --locked ruff format --check . && uv run --locked mypy app migrations scripts tests && uv run --locked pytest tests/unit -q --tb=no)
scripts/test-db.sh integration
scripts/test-db.sh coverage
npm --prefix apps/web run check
npm --prefix apps/web run test:coverage -- --reporter=default --reporter=junit --outputFile.junit=test-results/unit.xml
scripts/test-db.sh e2e
scripts/check-contract.sh
scripts/check-dependencies.sh
scripts/check-secrets.sh
```

先行確認では追加試験の資産IDが未定義になり得ると型検査で指摘され、存在確認後に定数へ束縛した。先行E2Eは初回3件とも0秒のエラー。ローカルにブラウザキャッシュがなく、対応Chromium取得後は3件成功。匿名化結果だけから個別原因は断定しない。

全件E2E初回は35件中34件成功、case-14が失敗（6.47秒）。収集順に対応する既存の狭幅キーボード・取消・状態操作・集計試験を `--grep 'keyboard, cancellation' --repeat-each=3` で再実行し3件成功。初回の詳細は秘密保護のため保存せず、原因未確定。試験条件や期待値の緩和はない。

単独で全件を再実行し35件成功。初回失敗の原因特定とは区別する。今回の9つのComposeプロジェクト名でコンテナ・ボリューム・ネットワーク・専用イメージの残存がないことを確認した。

|区分|M3-03|今回成功|ローカル秒|
|---|---:|---:|---:|
|API単体|205|205|9.83|
|実PostgreSQL統合|165|167|87.415|
|API合算|370|372|95.074|
|Web単体|118|118|1.84|
|Chromium E2E|33|35|106.348|
|通常回帰|521|525|—|
|T5通常・最適化（再掲）|各75|各75|14.205・14.124|

単体はランナー表示、その他は匿名化JUnitの各ケース時間の和で、Compose構築時間は含まない。最終実行の失敗・エラー・スキップ各0件。372＋118＋35で算出し、統合、保護試験、先行確認、再試行を重複加算しない。API行95.10%（1,224/1,287）、Web行92.91%（603/649）は基準と同じ。採択済みADR19件、下限80%・70%を維持。Ruff・mypy、Web整形・Lint・型検査・ビルド、[OpenAPI](openapi.json)と[生成型](../apps/web/src/api/generated/schema.d.ts)の再生成照合が成功。npmとPython依存監査は検出0件（Python 68件、除外0）。秘密情報検査、必須7チェックと成果物4件の最終照合結果はPRに残す。

## 自己判定と引継ぎ

以下は第1回提出時の判断。最終判定は[承認記録](#人間による最終承認)を参照。

T1の入力・認可、T2のDB整合、T3の競合・原子性、T4の実画面、T5の所有確認・回収、T6のローカル品質を上記範囲で確認した。AC-05〜07は自己検証で適合。AC-02・04・08・11は表の対象分のみ評価した。新たに再現が確立した製品不具合はない。case-14の初回失敗、読取検査の期待値と観測順、両ロールの開示、T5の維持を独立レビューで重点確認する。M3-04とM3-1全体の正式完了は独立レビューと管理者判断を要する。

M3-2のユーザー管理、特にM3-06の実管理APIとの競合とM302-03・04（Accepted、単一業務取引と試験ごとのエンジン破棄の前提）の再評価、M4の監査閲覧・CSV、M5の本番相当検証は未着手。M106-05追加5種類は未実施・代替なし。M107-01はAccepted・改善未実施。minimatch保守の残存事項、M3-02の初回case-17とコミット例外補助検証の原因未確定を維持する。

上流応答自体の消失、実ネットワーク障害全般、プロセスを越える台帳の永続的障害復旧、人間の本人照合の正確性、年0000・閏秒は保証外。実BFCache復元、12時間実経過、新規OS、実機ブラウザ、支援技術、本番相当環境、長時間負荷は未検証。

## 人間による最終承認

2026-12-30、管理者は [第1回の指摘対応](m3-04-review-01-response.md)と[第2回の独立再検証](reviews/m3-04-summary.md)を確認し、`2e33c5a37ab05c2097d9133d8506a3b3e16e3166` でM3-04およびM3-1「貸出・返却・状態変更と追跡」の完了を承認した。M304-01〜03はResolved、新規指摘・残存必須修正・残存任意改善は各0件。第3回は不要。

[各工程の承認](#採択済みの根拠と今回の差分)と[要求対応表](#要求と受入条件)に基づき、D-M3-01〜10、UI-004・006、FR-002・006〜011・014の該当範囲について、貸出・返却・状態管理・履歴・業務監査記録・集計の整合を確認した。AC-05・06・07およびAC-02・04・08・11のM3-1対象部分を充足。M3全体の判定は含まない。

|承認時の指標|実績|
|---|---:|
|採択済みADR|19件|
|API単体＋PostgreSQL統合|205＋182＝387件|
|Web単体＋Chromium E2E|121＋35件|
|通常回帰|543件（失敗・エラー・スキップ各0件）|
|API行|95.10%（1,224/1,287行）|
|Web行|92.91%（603/649行）|
|[必須CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52748710998)|7/7成功|

M2の377件から166件、M3-03の521件から22件増。最適化実行、T5再実行、限定反復、独立追加試験は重複加算しない。

[既存の引継ぎ](#自己判定と引継ぎ)を維持する。case-14・19・25の初回失敗原因は未確定。19はログイン入力段階まで特定した。OS・DB実時計の後退は未検証。M3-05はユーザー管理の調査・設計。M302-03・04は改善未実施のままM3-06で再評価する。
