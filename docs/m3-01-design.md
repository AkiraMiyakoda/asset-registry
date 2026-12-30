# Asset Registry｜M3-01 調査・設計

2026-12-30 ｜ **[完了承認済み](#人間による最終承認)** ｜ [仕様 v0.1.0](specification.md) 第3〜7・9・11・14・15節
調査開始時の基準 [650334217e6e57795a4d6e53648acab8a0d79dee](https://github.com/AkiraMiyakoda/asset-registry/tree/650334217e6e57795a4d6e53648acab8a0d79dee)。以下のパスはこの版のルート相対。設計の承認は実装許可や仕様改訂を意味しない。正式なAPI契約の更新はM3-02で行う。

## 1　工程と受入の対応

提示の8工程を維持する。貸出先選択は貸出に必要なので読取部分だけを前半に置く。ユーザーの変更は別の競合・セッション失効試験を要するため分離する。

|工程|範囲と出口|
|---|---|
|M3-01|調査、設計、自己検証、独立設計レビュー2回を経て2026-12-30に完了承認|
|M3-02|承認後の別指示で6表保護、移行、貸出・返却・状態・履歴・詳細と承認された候補取得、監査、契約・型、実DB競合試験。保護を整える前に新表を含む試験を走らせない|
|M3-03|詳細操作・貸出先選択・履歴と画面単体、Chromium|
|M3-04|M3-1総合。実遷移で集計・一覧、回帰、権限・並行性、未検証範囲を確認|
|M3-05|ユーザー管理設計。最後のADMIN、再有効化、初回変更・再設定情報の受け渡しも判断|
|M3-06|管理API・全端末失効。貸出との相互競合を実DBで検証|
|M3-07|管理画面と端末切替・失効の導線|
|M3-08|M3-2とM3全体の受入。両工程をまたぐACを再判定|

|要求|既存の根拠と実装予定|受入の観測点|
|---|---|---|
|FR-002、NFR-002|ADR-0014、02で各ルートにPermissionと対象判定、03で表示制御|AC-02・AC-11。直接要求でも越権不可、件数も本人限定。最後のADMINは06|
|FR-006、UI-004|ADR-0015、02で詳細投影と共有版、03で操作|他人の貸出先を秘匿、4状態の訂正と競合を回帰|
|FR-007、NFR-004|ADR-0004、02で借主保護・資産直列化・部分一意|AC-05・AC-06。成功時だけ有効1件とON_LOAN、同版で最大1成功|
|FR-008・FR-009|02で返却と状態コマンド、03で確認|AC-07。全許可辺、二重返却、復元、禁止辺、取消|
|FR-010、UI-006|02で本人条件付き履歴、03で一覧|AC-02・08関連。貸出先基準、空ページを含む件数・順序|
|FR-011、NFR-007・NFR-011|ADR-0016、02で監査追加と安全な要求ログ|AC-08・AC-11関連。成功1回1件、秘密・他人情報なし、要求を相関。監査閲覧はM4|
|NFR-006|03〜04で操作・通知・狭幅|自動検査とキーボード、フォーカス、色、読み上げの手動確認|

AC-04は集計回帰。AC-08の管理・CSV、AC-11の既存認証試験を本工程の新規達成に数えない。

## 2　基準実装の調査

- AGENTS.md、CONTRIBUTING.md、docs/{development-workflow,ai-development-policy,architecture,development-plan,test-strategy,specification}.md、ADR索引と0001〜0016、日英README、M1・M2検証記録とdocs/reviewsの公開記録の関連部分を照合。0001〜0003の構成、0005〜0011の固定・契約・セッション・品質・コンテナ・ライセンス・準備確認を継承。0012・0013のUUIDと認証境界も維持。
- docs/m1-08-verification.md、docs/m2-04-verification.mdに完了承認。M2の記録値はADR16件、API単体188＋統合89＝277、Web単体79、Chromium 21、重複除外377、API行94.63%、Web行92.67%、必須CI 7/7。今回の実測ではない。
- docs/openapi.jsonは12操作。apps/web/src/api/generated/schema.d.tsに資産・認証・集計等の型があり、貸出操作なし。apps/api/app/main.py の業務ヘッダー付与はassetsとdashboard限定。api/common.py の項目エラー許可表もassets限定。新パスの登録だけでは不足する。
- apps/api/app/auth/authorization.py に全対象Permission、scope_for、authorize、history_owner、lock_usersがある。lock_usersはUUID順だが取得集合を返さない。auth/service.py のrequire(write=True)は本人を先にロックする。authorized_asset_writeは登録・編集限定。authorized_writeのowner_under_lockでは複数人の順序を守れない。authorized_readは本人共有保護と終了検査済み。
- api/assets.py のgetAssetは現在資産だけを読む。updateAssetは保護後の再確認、版、無変更、上限、条件更新、監査の順。audit_assetは登録・編集専用。auth/tables.pyと0003_assetsの監査CHECKを同時に見直す。persistence/database.py はUTC、通常statement_timeout 2000ms、pool_timeout 2秒。全取引の制限時間とは異なる。
- infra/postgres/Dockerfileは18.7-bookwormのdigest固定、apps/api/uv.lockはSQLAlchemy 2.1.10。新しいドライバー、認可基盤、依存、分離レベルへの変更は不要。

## 3　状態と版

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE : 登録
    AVAILABLE --> ON_LOAN : 貸出
    ON_LOAN --> AVAILABLE : 返却
    AVAILABLE --> MAINTENANCE : 開始
    MAINTENANCE --> AVAILABLE : 終了
    AVAILABLE --> RETIRED : 除籍
    MAINTENANCE --> RETIRED : 除籍
```

登録を除き6辺だけ。自己遷移、再実行、貸出中の開始・除籍、メンテナンス中の貸出、除籍後の復元を拒否。資産ごとに ON_LOAN ⇔ returned_at IS NULL が1件、他は0件。壊れた組を検出したら通常競合として隠さず更新中止、外部には汎用500、内部ではrequest_idで運用調査。自動補正しない。

ADR-0015は状態変更でも版加算を既定とする。**入力にも5操作すべてでversion必須**とする。状態だけの比較では返却後に再貸出された同じ借主の別貸出を古い画面から返却し得る。全実変更で保護下のid・元状態・期待版に一致する1行のみ更新、version＋1、updated_atはロック待機後のDB時計。時刻の一意性や単調増加は仮定しない。0行なら全取消。PATCHのstatus指定は422、ADMINの全状態訂正と同版無変更200（日時・監査も不変）は維持。

### 終了用の版予約

L＝2^53−1＝9,007,199,254,740,991。予約は判定規則であり、別列や事前加算は不要。認可と期待版一致を確認し、正規化後に差のない編集なら200で終了する。実変更では**変更後**がON_LOANまたはMAINTENANCEなら r＝1、他は r＝0。ロック下の現行版 v が **v ≤ L−1−r** の場合だけ1増加させる。条件外は409 ASSET_VERSION_LIMIT。版不一致は無変更でも409 ASSET_VERSION_CONFLICT。拒否時は業務変更・監査なし。

|操作（他の条件は成立）|L−2から|L−1から|Lから|
|---|---|---|---|
|貸出・メンテナンス開始|L−1|409|409|
|貸出中・メンテナンス中の実編集|L−1|409|409（既存異常）|
|返却・メンテナンス終了・メンテナンスからの除籍|L−1|L|409（既存異常）|
|AVAILABLEからの除籍、AVAILABLE・RETIREDの実編集|L−1|L|409|
|同版無変更編集|維持|維持|維持|

登録時はAVAILABLEで版1。継続状態に入る・留まる全更新で新版はL−1以下となるので、終了に1回分が残る。LでAVAILABLEに戻った後の再貸出等は不可。全状態の訂正はこの版条件内で維持する。別の保護条件に反する操作を許す規則ではない。

直接SQL等で既に継続状態かつLなら通常操作では救済できない。移行前検査で検出したら中断。稼働中の発見時も実変更を拒否し管理者へ調査・移行判断を引き継ぐ。状態と貸出件数の破損は前述の整合性異常として扱う。循環、リセット、暗黙の型変更、自動再送を禁止する。

## 4　保存と移行

|loans列|候補と制約|
|---|---|
|id|uuid PK、Python UUIDv4。DB生成より既存発行・試験追跡に合わせやすい。v7の局所性より時刻非依存を優先|
|asset_id|uuid NOT NULL、assets.id FK|
|borrower_id、checked_out_by|各uuid NOT NULL、users.id FK。借主と実行者を分離|
|checked_out_at|timestamptz NOT NULL、保護後のDB時刻|
|returned_by、returned_at|users.id FKのuuidとtimestamptz。両方NULLで開始、両方設定で終了|

FKは削除連鎖なし、親削除RESTRICT。CHECKは両方NULLまたは両方非NULLかつ返却日時≧貸出日時。時計逆行なら捏造せず取消。終了は対象id・asset_id・returned_at IS NULLを条件に両列だけを一度更新。過去の実行者が後日無効でも返却を妨げない。

- ADR-0004既定のUNIQUE (asset_id) WHERE returned_at IS NULL。単純な資産一意では履歴を残せず、通常の(asset_id,returned_at)一意ではNULL重複を防げない。[PostgreSQL 18 部分索引](https://www.postgresql.org/docs/18/indexes-partial.html)
- 全履歴(checked_out_at DESC,id DESC)、本人用(borrower_id,checked_out_at DESC,id DESC)。無効化用(borrower_id) WHERE returned_at IS NULLはM3-05で件数・計画を見て判断。資産別検索は既定外。索引増で書込負荷が増える。totalの全件処理は残る。
- PK、FK、必須、対のNULL、時系列、最大1件はDB。状態との同値、借主有効、終了後の再編集禁止、監査との対応は許可された取引経路で保証。他表参照CHECKは使わない。[制約の範囲](https://www.postgresql.org/docs/18/ddl-constraints.html) 遅延制約トリガーなら直接更新にも検査可能だが両表の全経路・ロック・移行復旧・試験データ作成が複雑になる。今回は導入しない。
- asset_migratorがDDL、管理者は保守専用。asset_appはloansの7列参照、先頭5列INSERT、返却2列UPDATEだけ。DELETE、TRUNCATE、貸出時情報UPDATE、返却値付きINSERT、PUBLICへの追加権限なし。監査INSERTのみ。既存users権限維持。assetsにはUPDATE(status)だけを追加する。一般編集・登録での状態指定、管理番号の変更・再利用、物理削除は禁止。表単位の更新権限は付与しない。ADR-0015のM2権限からの変更理由と直接SQLの限界は[ADR-0017](adr/0017-loan-model.md)を参照。[列権限と表権限](https://www.postgresql.org/docs/18/sql-grant.html)
- 0003_assetsから次の単一head候補0004_loans。書込停止下の移行取引で資産・監査を排他保護し既存9組、状態、版予約違反の有無を確認。貸出根拠のない既存ON_LOANは中断・管理者判断。推測で履歴を作らない。他状態・版・既存監査・認証行を保持し、表・索引・14組CHECK・権限を一括反映。旧版アプリとの混在は避ける。失敗時は取引取消とhead確認。
- 戻す場合も排他下でloansが返却済みを含め1件でも存在、新5監査あり、ON_LOANあり、旧制約不適合のいずれかなら拒否。許可時だけ権限・CHECKを戻し空表を撤去。データ削除で通さない。新旧head、既存行同一性、失敗後の権限も試験する。

## 5　取引と認可の手順

READ COMMITTED、同一物理接続、engine.beginの1取引。本人だけを先にロックしない。待機でデータが変わり得るので、別文で再読する。[分離レベル](https://www.postgresql.org/docs/18/transaction-iso.html)・[ロック順序](https://www.postgresql.org/docs/18/explicit-locking.html)

1. 既存HTTP境界を通し、取引内でCookieから非ロックで本人候補を引く。期限・有効性・認証版、CSRF、PermissionのDENYを先に検査し、session_id、本人UUID、role、auth_version、操作を不変の照合基準にする。これは最終許可ではない。require(write=False)だけではCSRFが未検査なので既存検査を共通化する。
2. 貸出は本人と貸出先。MEMBERの他人指定は存在確認前に403。返却は資産IDで有効貸出のid・borrower_idだけ先読み、本人とその借主を対象とする。該当なしなら本人のみ。状態操作は本人だけ。過去の貸出実行者は更新対象外。自分宛ては重複排除。
3. U＝全関係ユーザーをUUID昇順FOR UPDATE。lock_usersの取得IDを確認できる形にし、欠落行が後で現れても無保護で採用しない。本人未取得なら401。別文で元のCookie・CSRF、期限、本人、版、現在ロール、Permissionを再検査。欠落・無効な貸出先は同じ409。以後の認証照合は既に保護した本人だけを対象とし、新しい本人行を取りに行かない。
4. A＝資産をIDでFOR UPDATE、再認証後に不存在404。L＝その資産の現在の有効貸出を別文でFOR UPDATE、再認証。行がない場合もAが全正規操作を直列化。状態と件数を確認。返却は**現在の保護済み貸出**でOWN判定、他人なら403。現在貸出なしなら409。先読みとid・借主が違えば差し替えを禁止し409（他人なら403優先）。ユーザーを追加ロックせず取引終了。変化した借主の属性は読まない。保護済み借主の有効性を確認。無効な有効貸出は異常として中止し管理者調査。
5. 対象認可後に版不一致、禁止遷移、変更後の版予約条件を判定。貸出INSERTまたは返却UPDATE、資産条件更新、監査INSERT、応答の実体化。部分一意は対象述語を指定したON CONFLICT DO NOTHING RETURNINGで衝突だけを判別し、待機後に再検査して0行なら409。無関係な制約エラーを競合に変換しない。書込待機後も検査し、正常終了の最後のSQLで元の認証基準・権限・DB時刻を再確認、直ちにCOMMIT。照合関数は取引内のみ。例外は外まで伝播、接続解放後に応答。外部通信なし。
6. 読取はauthorized_read。本人FOR SHARE→別文で認証・許可→対象投影・件数・応答確定→終了再確認。期限切れは結果破棄。最終検査の[DB時計](https://www.postgresql.org/docs/18/functions-datetime.html)から確定までの経過、確定後の失効・配信取消、管理SQL、別要求間の同一スナップショットは保証外。COMMIT応答消失は結果不明であり、取消済みと断定しない。

### 競合表

W＝U→A→L→書込→監査→最終検査。状態操作も有効行の有無を点検。Wの拒否・異常は全体取消。表は同一期待版を出発点とし、先行成功後の新しい版での別要求は別判定。

|競合|待機点と再確認|許可結果|
|---|---|---|
|1 同一資産の貸出|W同士、共通UまたはAで待ち、版・状態・L再読|最大1成功、後続409。先行取消なら後続成功可|
|2 同一貸出の返却|借主U、A、Lを再確認|最大1終了。二重返却409、別貸出に適用しない|
|3 貸出と開始|共通UまたはA後、AVAILABLEと版確認|片方のみ、後続409|
|4 貸出と除籍|同上。除籍後の復元なし|片方のみ、後続409|
|5 返却と再貸出|A後の版と有効行を確認|貸出先行なら貸出不可。返却先行でも旧版貸出409、新版で明示貸出可|
|6 基本編集と状態|編集は本人U→A。双方で版を再読|実変更の後続409。無変更編集先行なら状態変更可|
|7 別ADMIN|Uが異なっても同じAで直列化|各自の権限と版で判定。後着による上書きなし|
|8 ADMIN代理貸出|実行者と借主のUを昇順。互いに相手へ貸す場合も同順|有効な借主のみ。異なる資産なら両成功可|
|9 失効・権限変更|U前に失効確定なら再認証不可。U後の失効処理は待つ。A・L待ちで期限を再確認|旧セッション401、再ログイン後の権限不足403。業務先行なら確定後失効可|
|10 監査失敗|W末尾のINSERT拒否・待機後の期限切れ|履歴・資産・監査すべて未確定。監査だけを再試行しない|
|11 DB異常|ロック待ち、文タイムアウト、デッドロック、接続異常|確定前エラーは全取消、汎用503等。確定結果不明は再照会|

M3-2ではADMIN集合を変更し得る操作のみ共通DBロックをUの前に取る。対象がADMINか不確かな場合も先に取り、最後の有効ADMINを再集計する。無効化は実行者・対象U後の別文でborrower_idの有効貸出を確認。貸出先行なら無効化409、無効化先行なら貸出先不適格。返却先行なら他の有効貸出がない場合のみ無効化可。貸出実行者であるだけでは無効化を妨げない。本人の無効化・昇降格は同取引のinvalidate_sessionsで全端末を失効。失効単独も先にU。対象が借主でロールだけ変わっても貸出は保持。ロック種類と管理契約は05に残す。

## 6　API契約候補

相対基点 /api/v1。以下のAは /assets/{id}（uuid）。全成功200。Vは追加キー禁止のJSON {version}、既存厳格整数1〜L。CはVに省略可のborrower_id（指定時UUID、null不可）を加える。省略時は両ロールとも認証本人。ADMIN画面では自分を含め明示選択させる。MEMBERは省略し、本人と同じIDの指定でもサーバー値を使う。

|メソッド・パス|operationId / Permission|入力 → 応答|対象・監査action|
|---|---|---|---|
|POST A/checkout|checkoutAsset / CHECKOUT|C → R|ALL・OWN、asset.checked_out|
|POST A/return|returnAsset / RETURN|V → R|ALL・OWN、asset.returned|
|POST A/start-maintenance|startMaintenance / MAINTENANCE_START|V → R|ADMIN、asset.maintenance_started|
|POST A/end-maintenance|endMaintenance / MAINTENANCE_END|V → R|ADMIN、asset.maintenance_ended|
|POST A/retire|retireAsset / RETIRE|V → R|ADMIN、asset.retired|
|GET A|getAsset / ASSET_DETAIL|id → D|両者、読取監査なし|
|GET /loans|listLoans / HISTORY|P → Page&lt;H&gt;|ALL・OWN、読取監査なし|
|GET /borrowers|listBorrowers / USER_LIST|Pとq → Page&lt;B&gt;|ADMINのみ、読取監査なし|

- R＝{id,status,version,updated_at}。成功後に詳細再取得。D＝既存AssetResponseを基にした専用詳細型。非貸出はcurrent_loan:null、MEMBERは貸出中に{is_mine:boolean}だけ、ADMINは{borrower:B,checked_out_at}。既存一覧・登録・編集に借主を混ぜない。資産と有効行を単一文で投影し、MEMBERではusers結合なし、本人比較をSQLで行う。貸出先のUUID・氏名・日時を他人に返さない。
- P＝page既定1、1〜2147483647、page_size既定20、1〜100。既存の十進入力規則、未知条件拒否。Page＝{items,total,page,page_size}。H＝{id,asset:{id,asset_code,name},checked_out_at,returned_at,borrower}。timestampはUTCの日時文字列。返却日時nullで貸出中を表す。借主はADMINにB、MEMBERに固定の本人表示用リテラルSELF。実行者は含めない。現在の名称を表示、改名前のスナップショットは持たない。無効化済み利用者の過去履歴も消さない。
- history_ownerから導くborrower_id条件を共通CTE内で適用し、件数とページを一文で取得。外側もchecked_out_at DESC,id DESC、totalからページへの左結合で空・範囲外も正しいtotal。MEMBERは他人のユーザー表を結合しない。ページ間の重複・移動は起こり得る。個別GETはUI-006に不要。将来追加時のみHISTORY_DETAILで同じ404 NOT_FOUND。
- B＝{id,display_name}。候補はis_activeが真の行に限定。候補・確認画面の双方に表示名と完全なUUIDを併記し、選択値にもUUIDを使用。表示名やページ内の順番で同定しない。q省略可、前後空白除去後1〜80文字、表示名の部分一致（ワイルドカードは文字扱い）、display_name ASC,id ASC。候補SQLはメール・パスワードハッシュ・認証版・セッション情報を取得せず、応答にも含めない。検索語は画面メモリ限定、要求のクエリ原文をログに出さない。候補選択は権限の証明にならない。借主有効性は貸出時に再判定。
- Cookie認証、全結果no-storeとX-Request-ID。POSTはX-CSRF-Token、既存check_originでOriginまたはReferer必須、両方あれば両方一致、重複・不適切なFetch Metadata拒否。業務JSON 64 KiB、認証8 KiB維持。GETは既存読取同様CSRF不要。入力検査が先でも対象の有無は調べない。
- エラーはcode/message/field_errors/request_id。401 UNAUTHENTICATED、403 FORBIDDEN・CSRF_INVALID・ORIGIN_REJECTED、404 NOT_FOUND（資産なし）、409 ASSET_VERSION_CONFLICT・ASSET_VERSION_LIMIT・CONFLICT（状態、重複、貸出先不存在・無効を区別しない）、422 VALIDATION_ERROR。500 INTERNAL_ERROR、DB障害503 SERVICE_UNAVAILABLE。非JSONは415 UNSUPPORTED_MEDIA_TYPE、容量超過は422。認証障害応答も継承。権限不足で現在版、借主、候補存在、件数を返さない。待機時間の完全な均一化は保証しない。
- 02でのみOpenAPIの業務パス判定、許可するエラー項目、Cookie・CSRFスキーム、応答ヘッダー、権限別union、時刻・整数境界を反映。既存の生成手順とscripts/check-contract.shでTS型まで差分照合。個別履歴、任意借主フィルター、管理APIを暗黙に増やさない。

## 7　監査

6節のPOST各行をactionの許可表とする。全5件でtarget_type＝asset、target_id＝更新結果の資産UUID、actor_id＝認証済み実行者UUID、occurred_at＝DBのclock_timestamp()、request_id＝サーバー採番UUID、イベントid＝別のUUIDv4。detailsはprevious_status、new_status、previous_version、new_versionのみを基本とし、貸出・返却だけloan_idを必須追加。貸出履歴に借主・実行者・日時、監査に誰がどの資産をどう変えたかを残す。借主情報を重複保存しない。

認証7種類の組と既存asset.created・asset.updatedを維持。新5件はactorとtargetがともに非NULLのassetだけをCHECKで明示許可。接頭辞による一括許可なし。detailsは操作別許可キーを生成側で制限。認証監査や編集用ヘルパーに新操作を誤分類しない。RETURNINGなしの追加専用。失敗、拒否、重複時の成功監査は0。要求ログは既存イベント種別・request_id・メソッド・ルートひな型・ステータス・時間だけ。生URL、検索語、入力、個人情報、Cookie、CSRF、session_epoch、SQL引数を含めず、例外・代理サーバー出力も点検。閲覧はM4。

## 8　Web

- Reactとハッシュ遷移を継続。#/assets/{id} に状態のテキストと利用可能な操作を置く。AVAILABLEは両者に貸出、ADMINだけ開始・除籍。ON_LOANはADMINまたは本人だけ返却。他人への貸出は「貸出中」とだけ表示。MAINTENANCEはADMINだけ終了・除籍、RETIREDに遷移操作なし。全状態でADMINに基本編集。ADMINの候補は検索・ページ移動・選択・対象再確認、MEMBERは「自分に貸し出す」。除籍は管理番号・名称・復元不可を確認画面に明記、初期フォーカスは取消、取消後は元のボタンへ戻す。
- #/loans?page=…&page_size=… を追加。features/assets/model.tsのparseQuery、履歴復元時のリセット、routeInfo、検索破棄先を分ける。ADMIN「全員の貸出履歴」、MEMBER「自分の貸出履歴」。管理番号と名称から詳細へ、借主、貸出・返却日時、貸出中／返却済み、前後ページ・件数。日時はタイムゾーンを明示。読込中、履歴なし、範囲外から先頭へ、403、通信失敗と読取再試行を区別。
- features/auth/session.ts、features/assets/useRequest.tsのWeb Locks内のsnapshotと送信開始、session_epoch・履歴・世代・hash照合、AbortControllerと遅着破棄を継承。履歴、候補、詳細の要求は用途別に管理し同一画面内の別取得で書込を中断しない。送信中は多重操作禁止。失効・切替時は一覧、total、候補、検索、選択、確認、旧エラーも破棄。履歴stateには許可された照合情報だけ、借主・検索語・CSRFは保存しない。
- 409は再読して再選択。送信開始後の切断、タイムアウト、応答破損、確定不明の5xxは「結果を確認できません」とし自動再送しない。貸出・返却は詳細と本人範囲の履歴、状態操作は詳細と版を確認。途中の別操作があれば自身の成功を断定せずrequest_idがあれば調査用に案内。再操作は再読後の人間の選択に限る。
- 日本語、実ボタン・見出し・明示ラベル、Tab・Enter・取消、見えるフォーカス、画面遷移後の見出しとエラー要約への移動、読み上げ通知、色以外の状態表示。狭幅では折返しと表内スクロールを使用。

### 同名の貸出先の照合

M301-02（D-M3-07・09）。M3-03で次の手順を案内する。

1. 貸出を受ける本人は自分でログインし、「アカウント」（`#/account`）の「自分のユーザーID」で完全なUUIDを確認する。両ロールとも既存の `GET /api/v1/auth/me` で確認済みの `identity.user.id` を使い、セッション切替時には旧表示を破棄する。新しいAPIは設けない。
2. ADMINは本人が示すユーザーIDと候補の完全なUUIDを照合する。本人画面の他の項目を提示させない。候補と確認画面には選択した表示名と完全なUUIDを併記し、狭幅でも省略しない。メール等を追加開示しない。
3. 確認画面で両項目を再確認する。「本人と照合できない場合は貸出を中止してください」と明示し、不一致・確認不能なら取消で選択に戻り、貸出要求を送信しない。表示名や並び順で代替しない。
4. UUIDは照合用の識別子であり、認証・認可の資格情報ではない。送信時の借主は選択したIDに固定し、サーバーが権限と借主の有効性をロック下で再確認する。選択後の無効化で拒否されたら候補を再取得し、自動再送や同名の別人への置換をしない。

## 9　検証計画（未実施）

**T1 単体・HTTP**　独立期待表で4状態×5操作×両ロールと本人・他人・無効・不存在を網羅。許可6辺と拒否の前後差分、PATCH混入、CSRF・Origin・Cookie、401/403/404/409/422/415/500/503、64 KiB境界、UUID、厳格整数、L−2・L−1・L、ページ上下限、同時刻順序、候補同名、未知キー・エラー許可表、no-storeを検証。本人以外の行だけ増やしてMEMBERの明細・total・エラーが変化しないこと、発行SQLの投影、応答原文・ログ・試験成果物に他人属性や秘密がないことを確認。

**T2 実PostgreSQL**　空DBと0003からの往復・拒否、全列権限、旧9＋新5監査組と不正なNULL、PK・FK・日時・片側NULL・二重有効・複数返却済み、同時刻、更新0件、上限取消、監査失敗を検証。貸出行・状態・版・日時・監査を別接続で取引前後比較。旧版でのstatus更新拒否試験を残し、新headでは承認された列だけの差を検査。test_assets.pyの状態だけをON_LOANにする準備は正規の対を作り、故意の不整合は別試験に隔離。4状態の訂正試験を減らさない。

境界表の全セルを検証する。旧M2の全状態L−1→L成功期待は0003時点の記録として残し、新headでは継続状態の拒否と終了成功を対で試す。[試験戦略](test-strategy.md#m3-1-の検証計画)に競合・非開示・回収条件を示す。

**T3 競合**　5節の11行と、無効化・昇降格・全端末失効の両順序を対象にする。02は既存失効処理と実DBの制御された対象変更、06で管理API同士を検証。別接続の保持者、待機者、観測者を使い、test_assets.py同様に対象SQLの実行フックで物理接続PIDを採取。バリアで保持し、観測接続から[pg_blocking_pids](https://www.postgresql.org/docs/18/functions-info.html)に保持者PIDがあることと対象SQL・待機箇所を対応付ける。無関係PIDは不一致であることを確認。時間経過だけで合格にしない。共通Uで先に待つ組と、別ADMIN・別借主でAまで進む組を分離。L待ちは専用保持者で作る。通常試験は既存タイムアウト前に解放、異常試験では取消後の再取得、プール返却、残留取引なしまで確認。M106-05の未実施5種類は対象外で代替もしない。

**T4 Web・Chromium**　両ロールの貸出、代理返却・本人返却、他人拒否、開始・終了・両経路の除籍、確認取消、競合再読、結果不明の送信回数1、利用者切替・戻る・遅着、履歴と候補のページ・空・失効、狭幅と支援技術を試験。通常操作ごとに他書込を止め、遷移元−1、先＋1、他2状態不変、総数不変、4状態の和、全件・状態別一覧totalと導線を両ロールで比較。集計は従来の単一文、別要求間の固定値は保証しない。

T4の本人照合はM3-03で[照合手順](#同名の貸出先の照合)の表示・取消・送信先・選択後の無効化をWeb単体とChromiumで確認する。

### 試験DBの所有確認

**T5 試験環境の保護（M301-01、D-M3-10）**　製品の削除権限は増やさない。専用使い捨てDB、Compose識別・ポート・DB名の既存検査を維持する。

|対象|02での変更と確認|
|---|---|
|apps/api/tests/integration/test_auth.py のlock_stores、owned_auth_data、verify_stores|assets、audit_logs、login_limits、loans、sessions、usersの共通固定順で6表ACCESS EXCLUSIVE。初期空確認、6 OID、共通枠の件数・固定キー、bootstrap、ユーザー集合、試験発行UUIDの資産・貸出・監査を種別ごとに照合。認証専用試験では貸出0件|
|apps/api/tests/seed_e2e.py、apps/web/e2e/fixture.ts|既存owner・資産対応表に6 OID、期待貸出ID・資産・借主・実行者・返却状態・要求IDの台帳を追加。正規の成功応答のX-Request-IDと権限内履歴から記録。回収時にDBの全行をそのまま期待値にしない。照合不能なら変更SQL発行前に停止|
|同上の監査照合|現行E2Eは全資産監査のactorを管理者に限定。登録・編集・状態操作はそのまま、貸出・返却だけ許可された所有者と台帳を照合。貸出ごとに開始1、終了0/1、loan_id、対象、実行者、借主、要求ID、状態との一致を双方向検査。無関係行や余分な監査を許さない|
|integration/test_asset_schema.py、test_e2e_guard.py|5表スナップショットを6表へ。表差替え、余分な貸出、所有違い、偽の対応、共通枠異常で全変更SQL発行0件。貸出削除後・終盤の失敗で全6表が直前と一致。初期化失敗時も部分残存なし|
|integration/test_postgres.py、unit/test_readiness.py、移行試験・日英README・運用手順|head固定値・モック・旧権限期待・表数表記を点検。0003固有の過去記録は保持し、現行手順と分ける|

統合試験とE2Eの初期化・回収は各々1取引。初期化確定後だけ回収へ。どちらの取引でも6表の排他ロック取得後、最初の変更SQLより前に、次の検査を行う。

- [認証サービス](../apps/api/app/auth/service.py)の `GLOBAL_KEY = bytes(32)`（ゼロ値32バイト）を正規値とする。[初期移行](../apps/api/migrations/versions/0002_auth.py)の共通枠と同じ値。毎回 `login_limits` の `scope='global'` **全行**のsubject_keyを読み、正確に1件かつ固定キーと完全一致することを必須とする。キーで先に絞ると余分な行を見落とす。
- [統合試験](../apps/api/tests/integration/test_auth.py)の初期取得値は正規性の根拠にしない。固定値との照合に合格した後だけ復元用の初期値を保存する。[E2E](../apps/api/tests/seed_e2e.py)の固定値検査を維持し、両経路で初期化前の空状態・試行数ゼロ、回収前のOID・所有台帳等の既存条件もすべて満たすこと。最適化で消えるassertに依存せず明示的に拒否する。
- 所有確認に失敗したらINSERT・UPDATE・DELETE等の変更SQLを一切発行せず、6表を不変に保つ。回収開始後の例外では発行済み変更を含め全体をロールバックする。[T5の判定方法](test-strategy.md#共通枠と回収の検証)で両者を区別する。

照合後にloans→assets→監査→sessions→users→非global制限の順で回収、共通枠は正規の固定キーを条件に既存の復元処理を行い、更新件数1件を確認。例外は全取消。結果不明のE2Eは通信が届く前に止めた模擬ケースと実際に確定したケースを区別し、独立の試験側記録で証明不能なら回収を強行しない。

### T6 品質

固定ランタイム・ロックファイル・既存必須7チェック、API行80%・Web行70%のゲートを維持。契約差分、型、ビルド、静的検査、既存回帰、依存・秘密検査、成果物と重複除外件数を照合。独立レビューと人間の判定を分けて残す。

## 10　判断一覧

各行の先頭案がA〜Dと[第1回指摘対応](m3-01-review-01-response.md)を反映した承認済みの判断。実装工程と関連ADRは第11節を参照。

|ID・論点|推奨根拠と代案の得失|影響・残存リスク／検証|
|---|---|---|
|D-M3-01 保存|UUIDv4＋部分一意を継承。現在貸出別表なら参照は単純だが履歴との二重管理|新表・索引、書込負荷。T2|
|D-M3-02 状態整合・権限|既存取引＋status列限定追加が小変更。権限定義者関数は直接更新を抑えるが保守増。遅延トリガーは整合検査を強めるが移行が複雑|ADR-0015一部変更、直接SQLは保証外。T2・T3|
|D-M3-03 版|共有版必須と終了用1版予約で古い操作と返却不能を防止。状態だけなら入力は軽いが再貸出を見逃す|編集との競合増、継続状態ではL−1で実編集停止。T1〜3|
|D-M3-04 取引|全員先行保護＋再読。本人先行は既存処理を使えるが逆順待ち。分離レベル引上げは再試行契約が増える|認証内部の共通化、人気ユーザーで待ち。T3|
|D-M3-05 認可|既存ALL・OWN・DENYとSQL投影。共通全列取得後の画面非表示は実装が短いが漏えい|ロール別型と件数検査が必要。T1・T4|
|D-M3-06 API|5コマンド＋詳細拡張＋履歴一覧。個別GETは深いリンクに便利だが要求なし|追加の詳細再読とページ移動時の変動。T1・T6|
|D-M3-07 候補|専用GETは有効者・最小列に固定可能。将来のGET /users先行は再利用できるが管理項目との混在リスク。UUID手入力はAPI不要だが誤選択しやすい|同名は本人の完全なUUIDで照合。検索コストは残る。T1・T4|
|D-M3-08 監査|資産を対象にloan_idで連結。貸出対象方式は貸出検索に便利だが資産追跡を分断。別取引は欠落し得る|CHECK拡張、M4で関連照会。T2・T3|
|D-M3-09 Web|既存ハッシュ・世代管理と明示再読。本人IDをアカウントで確認し、照合不能なら送信中止。自動再送は簡便だが結果不明時に危険|再読後も自分の成功を証明できない場合あり。T4|
|D-M3-10 回収|6表一括保護＋固定キー・件数照合＋独立台帳。FKだけなら簡単だが混入した正しい参照を区別不能|所有不一致は変更SQL発行0件、途中例外は全取消。台帳不足時は回収せず調査。T5|

## 11　判断の対応と引継ぎ

|判断|設計根拠と候補|実装・検証|
|---|---|---|
|A・B、D-M3-01〜03|[0015の補足](adr/0015-asset-model.md#m3-01-の補足)と[0017](adr/0017-loan-model.md)。状態列、部分一意、終了用の版|02のDB・API、03の409表示、04の総合。T1〜4|
|D、D-M3-04|[0014](adr/0014-authorization.md)と[0018](adr/0018-loan-transactions.md)。関係者・再検査|02、04、05〜06の失効設計と実API、08。T2・T3|
|C・D、D-M3-05〜09|[0016](adr/0016-asset-api-audit.md)と[0019](adr/0019-loan-api-audit.md)。開示、契約、監査、画面|02〜04。T1〜4・T6|
|D、D-M3-10|[試験戦略](test-strategy.md#m3-1-の検証計画)。所有証明と取消|02で保護、03〜04で実導線、08で回帰。T5|

[開発記録](development-log-2026-12-30.md)に初案と管理者判断を分けて記録。[開発計画](development-plan.md#m3-の工程分割)と[アーキテクチャ](architecture.md#m3-1-の設計境界)を参照。無効化等の管理契約はM3-05、監査閲覧・CSVはM4、本番相当性能・HTTPS・バックアップ復元はM5。M106-05追加5種類は受容済み・未実施で再実行・代替なし。M107-01はAccepted・改善未実施。12時間実経過、実BFCache、新規OS等も未検証のまま。

## 人間による最終承認

2026-12-30、管理者は[Issue #25](https://github.com/AkiraMiyakoda/asset-registry/issues/25)・[PR #26](https://github.com/AkiraMiyakoda/asset-registry/pull/26)の設計工程M3-01の完了を承認した。レビュー基準mainは `72a7eedf36f14cdc8071a23d769b0680418bd5db`。第1回対象は `b4c218c161e4a89b51fcb438f0598a85d9136ede`、第2回・最終承認対象は [27a1beaa85256fc37f1630f81d993e967d6834f0](https://github.com/AkiraMiyakoda/asset-registry/commit/27a1beaa85256fc37f1630f81d993e967d6834f0)。

[独立設計レビュー2回](reviews/m3-01-summary.md)を経てM301-01・M301-02の設計上のResolved判定、D-M3-01〜10、[ADR-0015の補足](adr/0015-asset-model.md#m3-01-の補足)を承認した。[ADR-0017](adr/0017-loan-model.md)・[0018](adr/0018-loan-transactions.md)・[0019](adr/0019-loan-api-audit.md)を正式採択し、採択済みは計19件。残る必須修正はなく、第3回は不要と判断した。管理者は最終文書差分を確認し、表記修正と必須CIの成功を条件にマージを承認した。

[第2回対象CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52690577033)は必須7/7成功。公開成果物4件の再集計はAPI単体188件（合算から統合を差し引いた値）、PostgreSQL統合89件、API合算277件、Web単体79件、Chromium 21件。重複除外377件成功、API行94.63%（1,023/1,081）、Web行92.67%（481/519）。これは既存機能の回帰結果であり、M3の新規業務機能は未実装・未検証。

### 承認済みの引継ぎ事項

- **M3-02（未着手）**　貸出表の追加移行、部分一意索引、6遷移と5操作API、状態操作・既存編集APIの版予約を実装する。関係ユーザーをUUID昇順に保護し、先読みした貸出の再照合、待機後・確定直前の再認証、貸出・資産・監査の原子性を実PostgreSQLで検証する。対象SQLの接続PIDと実ブロッカーを照合する。MEMBERの本人条件・開示制限とADMIN専用候補APIも対象とする。
- **M3-02の試験DB**　[共通枠と回収の6条件](test-strategy.md#共通枠と回収の検証)を統合試験とE2Eの両経路で検証する。6表の排他保護と所有確認、共通枠の正規固定キー1件の照合、所有不一致で変更SQL発行0件・6表不変、途中例外で全表ロールバックを通常Pythonと最適化実行の双方で実証する。
- **M3-03**　貸出・返却・メンテナンス・除籍・履歴画面、本人UUIDの確認、同名候補の照合と照合不能時の中止（貸出POSTなし）、利用者切替時の保護データ破棄を実装し、Web単体・Chromiumで確認する。人による照合の正確さは保証できない。ユーザー管理はM3-2に残す。
- **未検証範囲**　上記の実装・検証には別途着手指示が必要。M106-05の追加失敗注入5種類は受容済み・未実施で再実行や代替なし。M107-01はAccepted・改善未実施。[minimatch保守](reviews/minimatch-summary.md#判断と引継ぎ)の初回E2E個別原因、実入力での到達性・負荷再現、過去の検出時期の差も未確認。実BFCache復元、セッション12時間の実経過、新規OS、実機ブラウザ、本番相当環境などの既存の未検証事項を引き継ぐ。
