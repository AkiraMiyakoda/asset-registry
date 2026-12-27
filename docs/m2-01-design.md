# M2-01 資産管理・検索・ダッシュボード設計

[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15) ｜ [仕様 v0.1.0](specification.md) ｜ [開発計画](development-plan.md) ｜ [検証計画](test-strategy.md#m2-資産管理の検証計画)

基準は M1 完了時の `83d0287a2d4173f9fea2c2cef83c1cbea978d9b1`。2026-12-28 に管理者が D-M2-01〜12 と全状態での基本情報訂正、業務監査、書き込み再確認の方針を承認した。以下は将来の実装設計。[第1回指摘への対応](m2-01-review-01-response.md)と第2回独立設計レビューを経て、[M2-01 は完了承認済み](#人間による最終承認)。設計承認時の契約は認証・ヘルスチェックのみ。[現行 OpenAPI](openapi.json) と [M2-02 の実装・検証](m2-02-verification.md) は別途参照。

## 要求と判断の対応

| 判断 | 設計と要求 | 検証先 |
| --- | --- | --- |
| D-M2-01 | D-05 の資産部分。UUIDv4、SQLAlchemy Core、0003_assets | M2-02 移行・DB 権限 |
| D-M2-02・D-M2-03 | FR-004・006、AC-03。管理番号、文字数、空欄 | M2-02 境界・重複、M2-03 フォーム |
| D-M2-04・D-M2-05 | FR-006、NFR-004、AC-03。4状態、訂正、PATCH と版 | M2-02 並行編集、M2-03 競合表示 |
| D-M2-06 | FR-005・014、UI-002・003、AC-04。検索、ページ、集計 | M2-02〜04 絞り込みと総数 |
| D-M2-07・D-M2-08 | UI-005、NFR-003・011、AC-11 の入力・秘匿 | M2-02 本文・エラー、M2-03 通知 |
| D-M2-09 | FR-002、NFR-002、AC-02・11 の資産操作。現在の権限と失効 | M2-02〜04 両ロールと待機 |
| D-M2-10 | FR-011、NFR-004・007、AC-08 の資産操作 | M2-02 監査・取消・相関 |
| D-M2-11 | UI-002〜005、NFR-006。日本語、React、ハッシュ遷移 | M2-03・04 Web・E2E・手動確認 |
| D-M2-12 | 第15節。4工程と [ADR-0015](adr/0015-asset-model.md)・[ADR-0016](adr/0016-asset-api-audit.md) | 工程別 PR と独立レビュー |

## 入力規則

保存する12列、DB 制約・権限、版上限、移行は [ADR-0015](adr/0015-asset-model.md) に従う。登録・編集・将来の CSV は次の正規化を共有する。API で型と Unicode の妥当性を検査し、NUL・孤立サロゲートを拒否。変換後の Unicode コードポイント数を数える。結合文字は個別に数え、互換正規化は行わない。Web も同じ入力例を共有し、UTF-16 の length や maxlength 単独に依存しない。

| 項目 | 登録 | PATCH に指定した場合 | 正規化後の規則 |
| --- | --- | --- | --- |
| asset_code | 必須 | 指定不可 | 前後空白除去、ASCII の A–Z、a–z、0–9、ハイフン、下線のみ1〜40文字。検査後に ASCII 大文字化 |
| name | 必須 | NULL 不可 | 前後空白除去、1〜120文字 |
| category | 必須 | NULL 不可 | 前後空白除去、自由入力、1〜80文字 |
| manufacturer、model、serial_number | 任意 | NULL で消去 | 前後空白除去、各120文字以内。シリアル重複可 |
| notes | 任意 | NULL で消去 | CRLF・CR を LF に統一。非空白の内容があれば前後を含め保持、2,000文字以内 |
| version | 指定不可 | 必須 | JSON 正整数、1〜9,007,199,254,740,991。API は厳格な整数型、Web はデコード後の正の安全整数のみ検査し、元の数値表現は保証しない（[M201-04](adr/0015-asset-model.md#version-の補足設計)） |

入力の正本は固定版 Python の引数なし `str.strip()`。Web は送信前に JavaScript の `trim()` だけで不可逆に加工せず、同じ判定集合を明示して入力補助に使う。両端の除去対象は U+0009〜U+000D、U+001C〜U+0020、U+0085、U+00A0、U+1680、U+2000〜U+200A、U+2028、U+2029、U+202F、U+205F、U+3000。内部の空白は除去しない。備考の空白のみ判定にも同じ集合を使う。

API と Web の共有境界例では、各文字だけの値、両端に置いた値、途中に置いた値を比較する。U+001C・U+0085 は Python では除去、JS 標準 trim では保持。U+FEFF は Python では保持、JS 標準 trim では除去。U+3000 は両方で除去。U+FEFF は管理番号なら ASCII 検査で拒否する。必須欄の空白のみは拒否。任意欄の空文字・空白のみは NULL。登録時に省略した任意欄も NULL。PATCH の未指定欄は現在値を維持し、明示 NULL と区別する。例として ` pc-001 ` は `PC-001` と重複する。全角英数字や内部空白は拒否。

## 業務 API の契約案

パスは `/api/v1` からの相対。全操作に SessionCookie、変更操作には加えて CsrfHeader と既存の同一オリジン検証を適用。サーバーが現在の Principal と Permission を判断する。

| 操作・ID | Permission | 許可 | 入力 | 成功 |
| --- | --- | --- | --- | --- |
| GET /assets · listAssets | ASSET_LIST | 両ロール | 一覧条件 | 200 AssetPage |
| POST /assets · createAsset | ASSET_CREATE | ADMIN | AssetCreate | 201 AssetResponse、Location に詳細 API パス |
| GET /assets/{id} · getAsset | ASSET_DETAIL | 両ロール | UUID | 200 AssetResponse |
| PATCH /assets/{id} · updateAsset | ASSET_EDIT | ADMIN | UUID、AssetPatch | 200 AssetResponse |
| GET /dashboard · getDashboard | DASHBOARD | 両ロール | なし | 200 DashboardResponse（M2-04） |

- AssetCreate は入力表の version 以外の7項目。AssetPatch は version と、name・category・manufacturer・model・serial_number・notes のうち少なくとも1項目。許可リスト外の項目は同値でも422。id、status、日時、実行者、ロールの入力を認めない。
- AssetListItem は id、asset_code、name、category、status、updated_at。AssetResponse はさらに manufacturer、model、serial_number、notes、version、created_at を必ず返し、任意4項目は値がなければ JSON null。UUID は文字列、日時は UTC の ISO 8601（Z）、画面は Asia/Tokyo。貸出者情報は返さない。
- 新規は AVAILABLE・版1。ADMIN は AVAILABLE、ON_LOAN、MAINTENANCE、RETIRED の全状態で基本情報を訂正できる。除籍の復元、一般編集による状態変更、管理番号の変更・再利用、物理削除は禁止。認可後、対象が存在し版が不一致なら409。版一致で実質変更なしは現在値を200で返し、版・日時・監査を増やさない。
- AssetPage は `items: AssetListItem[]`、total、page、page_size。DashboardResponse は total と by_status。by_status は上記4キーすべてに非負整数を返し、0件も省略しない。除籍を含む合計が total と一致する。

### 検索とページ

| パラメーター | 挙動 |
| --- | --- |
| q | 前後空白除去、最大120文字、空なら条件なし。管理番号または資産名にリテラル部分一致。ASCII 英字の大小を区別しない |
| category | 前後空白除去、最大80文字、空なら条件なし。大小を区別して完全一致 |
| status | 指定時は4状態のいずれか1つ。空や未知値は422 |
| page | 既定1、1〜2,147,483,647 |
| page_size | 既定20、1〜100 |

条件間は AND。重複キー・未知キー・正の十進整数以外のページ指定は422。検索はバインド値と PostgreSQL の ILIKE を用い、明示した ESCAPE 文字自身、% と _ を順にエスケープする。管理番号は C 照合順序、資産名の非 ASCII の大小対応は DB ロケールに依存し、全半角・読みの変換はしない。

asset_code 昇順、id 昇順。OFFSET は64ビット範囲で (page−1) × page_size。[ADR-0016](adr/0016-asset-api-audit.md) の単一文でページと件数を取得。結果なし・範囲外とも200、items は空、total は該当全件数、指定ページを維持する。M4 は AssetFilter だけを共有して全件出力し、PageRequest は適用しない。固定パス import / export と UUID の解決順も確認する。

### 本文とエラー

業務 JSON は65,536バイト、認証 JSON は8,192バイトまで。既存の HTTP 境界で ASGI の body チャンクを累積し、追加前に残容量と比較する。Content-Length の有無や申告値、デコード後の文字数に依存しない。上限ちょうどは続行、超過で422。UTF-8 と JSON の検査後に項目制約を適用。エスケープ・空白も受信量に含む。M4 の CSV は本上限を流用しない。

| HTTP | code・用途 |
| --- | --- |
| 401 / 403 | UNAUTHENTICATED / FORBIDDEN、ORIGIN_REJECTED、CSRF_INVALID |
| 404 | NOT_FOUND（許可された操作の対象なし） |
| 409 | ASSET_CODE_EXISTS、ASSET_VERSION_CONFLICT、ASSET_VERSION_LIMIT |
| 415 / 422 | UNSUPPORTED_MEDIA_TYPE / VALIDATION_ERROR（UUID 形式、本文、項目、クエリ） |
| 500 / 503 | INTERNAL_ERROR / SERVICE_UNAVAILABLE、認証未設定は AUTH_UNAVAILABLE |

形式検査の415・422は認証に先行し得る。正常形式では未認証を401、権限不足を403とし、拒否時は対象の存在や内容を返さない。既存認証の429は維持。応答は no-store、X-Request-ID を付ける。

共通エラーは code、message、request_id と任意の `field_errors: Record<string, string[]>`。例は `{"name":["資産名を入力してください。"]}`。既知の項目名と検証種別から固定の日本語文を選ぶ。未知キー、入力値、例外本文、バリデーターの input・ctx、SQL、内部パス、秘密情報を転記しない。対応付け不能時は項目別情報を省略し、既存認証の応答に不要な null を追加しない。

### 実装時の契約更新

M2-02 は資産と下記 Identity の追加、M2-04 は集計を対象に、FastAPI で明示的なモデル・operation ID・セキュリティ・エラー・ヘッダーを定義する。API ディレクトリで `uv run --locked python -m scripts.export_openapi` の出力を比較し、承認範囲の差分を `docs/openapi.json` に反映。ルートで `npm --prefix apps/web run api:generate`、`./scripts/check-contract.sh` を実行し、生成型を同じ PR に含める。認証固有の Set-Cookie を資産操作に付けない。

### 認証 API の追加契約（M2-02）

`POST /api/v1/auth/login` と `GET /api/v1/auth/me` の成功応答で共有する Identity に、必須の読み取り専用文字列 `session_epoch`（`^[0-9a-f]{64}$`）を追加する。[ADR-0016](adr/0016-asset-api-audit.md#履歴照合用の非秘密識別子m201-01) の同じ導出を使う。既存の user、expires_at、Cookie、CSRF 専用応答、エラー、no-store を維持。失効済みの /me は401で識別子を返さない。

未知フィールドを無視する旧 Web は継続利用可能。厳密な応答比較、生成型の利用側、モック・固定データは M2-02 の契約変更と同時に確認・更新する。API を先行し、新 Web と旧 API の混在時は識別子欠落を照合不能として扱う。M2-01 では正本・生成型・実装を変更しない。

## 画面と認証状態

日本語 UI、React 標準機能と hashchange を使用。画面数が少なく、静的配信でも直接 URL を開けるため、ルーター・外部状態管理・グラフの依存を増やさない。既存の openapi-fetch と生成型、本人再確認・Web Locks・CSRF 処理を共有する。

| 画面 | ハッシュ | 表示・操作 |
| --- | --- | --- |
| 共通 | #/account | 利用者名・ロール、本人情報・期限、パスワード変更、ログアウト。共通ナビに実装済みの一覧・概況へのリンク |
| UI-002 | #/dashboard | 資産総数と4状態の件数。利用可能、貸出中、メンテナンス中、廃棄・除籍済みから各状態の一覧へ。総数から全件へ |
| UI-003 | #/assets | 検索・クリア、状態選択、自由入力カテゴリ、総件数、ページ操作。管理番号・名前から詳細へ。ADMIN のみ登録 |
| UI-004 | #/assets/{id} | 全基本項目と状態、日時。未設定は「—」。ADMIN のみ全状態で編集可。貸出操作は M3 まで表示しない |
| UI-005 | #/assets/new、#/assets/{id}/edit | ADMIN 用共通フォーム。管理番号は登録時だけ入力、状態は表示のみ。備考欄に機密情報の入力禁止を案内。保存成功後は詳細へ |

- ログイン後の既定は M2-03 で一覧、M2-04 から概況。初回・再読み込み・直接 URL・履歴復帰時は本人とルートを確認して取得し直す。確認中に保護画面を描画しない。未認証はログインへ、権限外は操作不可と一覧への導線、未知の画面・対象不存在は見つからない旨を表示する。サーバーでも毎回認可する。
- 例 `#/assets?q=PC&status=AVAILABLE&page=2&page_size=20`。本人確認済みの新規検索・クリアは1ページへ。確定条件をハッシュ、対応する非秘密の session_epoch を同じエントリの history.state に pushState / replaceState で同時に設定する。識別子はハッシュに含めない。詳細から戻るときも下記の一致条件を満たす一覧だけを復元する。直接詳細を開いた場合の一覧復帰は既定条件。
- 読込中、未登録、該当なし、範囲外、通信失敗、権限不足を区別。検索に再試行、範囲外には先頭への導線。保存中は二重送信を防止。結果不明時は登録なら管理番号で検索、編集なら詳細を再取得し、自動再送しない。
- 編集は取得版と変更欄だけを送る。競合時は同じ本人の画面内に限り入力を保持し、最新値との比較後に本人が再編集する。版の自動差し替えは行わない。版上限なら再送を促さず管理者への連絡を案内する。
- ラベル・必須表示・エラー関連付け・ライブ通知を提供。遷移後は見出し、入力不備では最初のエラー項目へフォーカス。キーボード操作、フォーカス表示、コントラスト、文字による状態表示を確認する。狭い画面は操作部を折り返し、表の横スクロールは表内に限定する。

### 履歴とセッションの照合

M201-01（M2-03）。履歴と比較するサーバー由来の session_epoch と、遅着応答を捨てるためのタブ内の世代カウンターを分ける。後者は再読み込みで消えるため復元の根拠にはしない。

1. 起動・再読み込み・戻る・進む・直接 URL・ページ復帰（pageshow と BFCache を含む）・別タブの認証変更通知で旧表示を隠し、旧要求を中断する。pagehide 時にも保護画面を隠し復帰確認まで描画しない。popstate と hashchange の重複発火は最新の遷移に集約する。pushState / replaceState 時も同じ遷移処理を呼ぶ。履歴条件を未確認のままフォームへ反映したり、一覧を先読みしたりしない。
2. 現行の Web Lock `asset-registry-auth` をログイン・ログアウト等と共有する。取得待ちの間に変わった遷移を破棄し、ロック内で現行エントリを取り直す。no-store の /me → /csrf → /me で利用者・期限に加えて両方の session_epoch の形式・一致を確認する。新しいセッションに切り替わった場合は旧状態を先に破棄し、旧要求の中で新しい状態を使って処理を継続しない。通知を取り逃しても履歴値だけを信頼しない。
3. 同じ有効セッションで history.state の識別子と現在値が一致し、遷移も最新の場合だけ、条件を検証して表示・送信する。要求開始までロック内で照合と実行を直列化する。履歴復帰で新しいエントリを積まない。現在の本人による新規検索・概況リンクは照合済みの世代で新規作成し、古い条件に新しい識別子を付け直さない。
4. 不一致、欠落、不正形式、照合不能時は旧条件を破棄し replaceState で検索条件のない既定画面に置換。識別子のない検索付き直接 URL と旧履歴は区別できないので同じ扱いとする。旧 q・category・status・page・page_size は API に送らない。有効な本人を確認できれば既定一覧（1ページ、20件、絞り込みなし）、401 はログイン、確認中・通信失敗・ロック利用不能時は保護データの取得を保留し再確認を案内する。現在の /me 側の識別子を確認できない場合（旧 API を含む）は本人確認未完了として保護データを取得しない。履歴側だけに識別子がない場合と区別する。条件なしの直接詳細 URL は本人確認・認可後に対象を取得できる。
5. ログアウト開始、失効、本人・セッション変更時はタブ内世代を進め、AbortController で旧要求を中止する。一覧・詳細・集計・検索控え・編集中データ・エラー・CSRF を破棄して保護画面をアンマウントする。応答時は世代、要求 ID、現在の表示対象が一致する結果だけを採用。旧処理の完了通知やエラーも破棄する。タブ間通知は変更事実だけを伝える。

Web が防ぐのは確認前・不一致時のアプリによる表示と再送。履歴に検索語が残り得るため機密情報は入力しない。過去の全履歴の消去、送信済み要求の取消、ロックに参加しない外部変更や確認直後の失効との原子的な同期は保証しない。API は履歴や識別子に頼らず、各要求で有効な Cookie と現在の権限、変更時の Origin・CSRF を強制する。

## 実装の境界

M2-02 は日英 README のホスト起動例と関連設定（Docker と同じ `--no-access-log`）、認証サービス・Identity・認証契約試験、apps/api 配下の assets、API ルーター、既存共通境界、監査定義、Alembic、試験と生成契約が対象。M2-03 は apps/web の App、認証状態と履歴照合・複数タブ制御、ナビ、資産画面と試験。M2-04 は両側のダッシュボードと総合確認。M2-01 ではこれらを変更しない。

M3 の貸出者は MEMBER の詳細で他人の氏名・メールを取得も出力もせず、他人への貸出有無のみ示す。M4 は監査閲覧と CSV 詳細（D-05 の残り）を確定する。M5 の本番相当検証、[M1 の受容事項](m1-08-verification.md#後続工程への引継ぎ)を維持する。

## 人間による最終承認

2026-12-28、プロジェクト管理者は [PR #16](https://github.com/AkiraMiyakoda/asset-registry/pull/16) の [全2回の独立設計レビュー](reviews/m2-01-summary.md)を確認した。第2回対象 `efe08ff5f2c9afbcb708bd715edac79989d00f29` の[必須 CI は7件成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52165162778)。M201-01〜04 は全件 Resolved、新規指摘・必須修正は0件。管理者は [ADR-0015](adr/0015-asset-model.md)・[ADR-0016](adr/0016-asset-api-audit.md) を正式採択し、M2-01 の完了を承認した。第3回独立設計レビューは不要と判断した。

承認は資産管理の設計に限定する。Resolved は設計上の解消であり、業務機能や認証 API の追加部分は未実装・動作未検証。M2 全体の受入は未完了。M2-02 の着手には別途指示を要する。
