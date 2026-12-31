# M4-1 仕様・OpenAPI変更確定案　改訂5

**2026-12-31 採択済み将来設計・未実装**　現行の[仕様書](../../specification.md)、[OpenAPI正本](../../openapi.json)、生成型には未反映。以下の案・候補の記載は採択した改訂5の粒度を維持する。現行クライアントで利用できる操作を示すものではない。

> 冒頭の基準表は採択時の版を固定したもの。後続の管理API反映は[最新契約との照合](#統合準備時点の契約照合)を参照。

[ADR-0024 Accepted](../../adr/0024-audit-read-boundary.md)／[操作別応答・UI](audit-ui-contract.md)。承認済みmainの固定版を使用。作業ブランチやリモート最新状態は基準に含めない。

|対象|Git識別子|
|---|---|
|main コミット|4f35aa16141aea4f5edb146c2e776599a5914cae|
|docs/specification.md v0.1.0（blob）|13abee8ae2678718b49629081e26d769cb489bf3|
|docs/openapi.json（blob）|7d593f73e92ef442109822c3dd63588ff11ab01b|

## 正式仕様に対する変更案

- FR-011、UI-008、AC-08：既存の通常ADMINによる操作・対象・実行者・日時の検索に要求ID完全一致と1件詳細を追加。対象と実行者の区別、追記限定、JST表示を維持。履歴は日時降順、同値なら内部ID降順。確定順の証明には使用しない。
- API一覧の GET /audit-logs を検索・行選択に限定し、GET /audit-logs/{detail_ref} を追加。仕様のベースパスは /api/v1。一覧許可は詳細許可を兼ねない。両要求とも[認可順序](../../adr/0024-audit-read-boundary.md#要求ごとの保証境界)を適用。
- 非機能要求の具体化：閲覧値の非保存、相関IDの区別、操作別投影、世代切替の破棄、操作復帰を追加候補とする。既存の監査書込み、保存スキーマ、他APIのエラー処理、既存品質目標は対象外。

## 正式OpenAPI追加候補

|操作|入力（案）|成功型|
|---|---|---|
|GET /api/v1/audit-logs・listAuditLogs|下記任意クエリ。本文なし|200 AuditLogPage|
|GET /api/v1/audit-logs/{detail_ref}・getAuditLogDetail|不透明な空でない文字列1個を必須パス値に限定。クエリ・本文なし|200 AuditLogDetail|

既知action完全一致、target_type（user / asset / unknown）、target_idとactor_id（完全UUID）、request_id（採番文字列の完全一致）、from・to（帯付きISO 8601）、page（1始まり既定1）、page_size（1〜100既定20）をAND結合。種別単独可、対象IDはuserまたはassetと対で指定する。指定なしは全件。開始を含み終了を除外、片側可、JST日指定は翌日零時を終了とする。検索変更で先頭へ。固定集合ではページ間の重複と欠落を許さない。新規記録によるページずれは再検索を案内。総数と行は同一文で照合する。空・範囲外は200と空配列、条件一致総数を維持する。

### 返却型の境界

- AuditLogPage：items（AuditLogListItem配列）、total（非負整数）、page・page_size（入力と同じ範囲）。
- AuditLogListItem：occurred_at（帯付き日時）、action（21種または固定UNSUPPORTED）、target_type、actor_short・target_short・request_short（各文字列またはnull）、detail_ref（文字列）。全キー必須。完全ID・summaryなし。
- AuditLogDetail：id（監査UUID）、occurred_at、action、target_type、actor_id・target_id（UUIDまたはnull）、request_id（対象業務の要求ID、未知操作のみnull）、summary_state、summary。全キー必須。短縮項目・参照・ページ情報なし。未知種別はtarget_type=unknownとする。
- [21組の許可表](audit-ui-contract.md)のactionとsummary_stateで分岐する閉じた応答型を提案。availableは操作に対応する型だけ、incompleteとunsupportedはnullだけを許可。Emptyは空オブジェクト。既知操作で共通部の帰属が契約違反なら投影を中断。未知種別の原文転送禁止。非開示条件はエラーにも適用する。

### 管理者承認済みの参照形式（正式契約未反映）

発行は既存Python標準ライブラリの secrets.token_urlsafe(24) を使用する方針。既存の apps/api/app/auth/service.py と同じ生成手段で用途・値は独立。無作為24バイトを3バイト単位で符号化し、末尾の余りやパディングがなく常に32文字。UUIDや監査IDを流用しない。

受理はルーティング後の単一パス値。デコード済み文字列に minLength=maxLength=32、pattern は ^[A-Za-z0-9_-]{32}$、ASCII全体一致。大小区別、空白除去・再デコード・補正なし。発行元の判定は構文検査に含めない。応答のdetail_refにも同じ型を用いる。未知操作では一覧の人物・対象・要求の短縮値も全てnull。

### 応答優先規則（両GET）

1. 経路不一致はルーター404。保護経路では初期401→403→入力422。構文不正は表を参照しない。既存頻度制限の適用経路では従来の判定位置を維持し、本提案で制限を新設しない。
2. 一覧実数0なら参照処理を全面省略し200候補。空配列・総数維持。発行429・表由来503は適用外。正数なら表利用不能503、計数可能なら予約込みのセッション数＋実数が500超で429（両超過でも優先）、次に全体＋実数が10,000超で503。上限一致は可。
3. 詳細は発行制限なし。表利用不能503、利用可能で形式正常だが不存在・別主体・別世代・満了・再起動後消失・対象なしは共通404。存在や原因を区別しない。
4. Dでの401→403が通常候補に優先。確認不能・取引結果不明・予期せぬ異常は500。正常終了後の非空一覧成功に限り[公開条件](audit-ui-contract.md)を適用。世代整合を確認できない場合はADR手順4に従い提供停止。成功本文を先送りしない。

既存共通エラー型を再利用し、503の操作別応答を追記する案。機械コード候補は429 AUDIT_SESSION_LIMIT、503 AUDIT_UNAVAILABLE、404 AUDIT_NOT_FOUND。field_errorsは項目名と固定理由だけ。業務要求IDを閲覧失敗のrequest_idに流用しない。409は更新競合専用で両操作は対象外。既存の他経路・全体エラー仕様を一括変更しない。

429は既存頻度制限 RATE_LIMITED と一覧発行 AUDIT_SESSION_LIMIT をコードで区別。Retry-After は待機秒数を確定できた場合のみ正整数で返す。既存頻度制限の確定値は維持。発行429・一時障害503では予約解除・他要求・復旧時点を確定できない場合は省略。待機後の成功も保証しない。最短満了や5分を再開保証に使わない。全応答no-store、推測時刻の表示・自動再送なし。

## 変更境界

正式採択後に別工程で追加を検討する範囲は上記2操作とその検索・パス・出力・応答定義、単一プロセス制約、表示上の失効案内だけ。detail_refの内部表は契約へ出さない。正式仕様・OpenAPI・生成型・CI・移行は今回変更なし。既存7ゲートと品質基準を維持。未実証の管理記録を既存14件の実績に加算しない。

## 統合準備時点の契約照合

2026-12-31、[PR #40統合後の固定版](https://github.com/AkiraMiyakoda/asset-registry/tree/9976608bdb9b9ba248b4aeba605f8c4448138844)を静的に照合した。上記改訂5の採択基準と将来の変更範囲を維持する。現行仕様書のblobは採択時と同じ。現行OpenAPIのblobは `536d667f7175e47e89b4cc8be18d21ed6b8417ae`、[生成型](../../../apps/web/src/api/generated/schema.d.ts)は `c77a27421d50298024091135ad5932efc80e9e48`。版番号だけで両時点を識別しない。

|照合点|現行契約と将来設計の境界|
|---|---|
|操作・型|採択基準の19操作に管理5操作が加わり、現行は20経路24操作。将来の監査一覧・詳細の両GET、listAuditLogs・getAuditLogDetail、AuditLogPage・AuditLogListItem・AuditLogDetailは未定義で、既存名と重複しない。仕様上の一覧要求と追加予定の詳細を区別し、いずれも現在は呼び出せない。|
|認証・認可|管理一覧・詳細GETはSessionCookieを使用。login・meのIdentityはmust_change_passwordとsession_epochが必須。ADR-0021・0022の通常利用可能なADMINだけが閲覧対象。失効・期限到達は401、認証済みの変更専用状態やMEMBERは403。画面の世代値やdetail_refで認可を代行しない。|
|読取りと権限|ADR-0014の同一接続・同一取引、本人保護、待機後と最終の再確認を要求ごとに維持。ADR-0016の原表INSERT限定を維持し、ADR-0024の補足は限定ビューの必要な投影の参照だけ。DB権限の実付与・撤回や公開時の成立性は別途確認する。|
|開示|ADR-0020の編集トークンは管理更新用。ADR-0023の管理7種と既存14種の保存内容をそのまま返さない。一覧は短縮値と行参照、詳細は許可した完全IDと操作別要約に分離。氏名・メール・編集トークン・生の監査JSONは非開示。未知操作・欠落は上記の許可型に従う。|
|ページとエラー|現行の管理一覧と同じ先頭1、既定20、上限100。ErrorBodyのcode・message・request_idと任意のfield_errorsを利用可能。閲覧要求のX-Request-IDと検索対象の要求IDを分離する。入力422、認可後の参照不成立404、内部異常500を維持。更新競合409は追加しない。|
|制限と障害|既存の頻度制限429と一時障害503の意味を維持する。AUDIT_SESSION_LIMIT・AUDIT_UNAVAILABLE・AUDIT_NOT_FOUNDは将来のコード候補。既存操作のヘッダーを変更せず、監査GETのRetry-Afterは上記の確定可能時のみ。空一覧、両上限超過、失効時の優先順位は改訂5を適用する。|

現行契約との間に設計変更を要する矛盾は確認していない。正式仕様・OpenAPI・生成型への反映は別途承認後の作業。実装時はその時点の正本で再照合し、[実行時の受入条件](readiness.md)を個別に確認する。
