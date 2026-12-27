# M2-01 資産管理・検索・ダッシュボード設計

[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15) ｜ [仕様 v0.1.0](specification.md) ｜ [開発計画](development-plan.md) ｜ [検証計画](test-strategy.md#m2-資産管理の検証計画)

基準は M1 完了時の `83d0287a2d4173f9fea2c2cef83c1cbea978d9b1`。2026-12-28 に管理者が D-M2-01〜12 と全状態での基本情報訂正、業務監査、書き込み再確認の方針を承認した。以下は将来の実装設計。補足の数値境界・応答・SQL・画面挙動を含む文書は独立設計レビュー待ち。[現行 OpenAPI](openapi.json) は認証・ヘルスチェックのみ。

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
| version | 指定不可 | 必須 | JSON 正整数、1〜9,007,199,254,740,991 |

空白の基準は API の Python str.strip() に合わせ、全角空白を含む境界例を Web と照合する。必須欄の空白のみは拒否。任意欄の空文字・空白のみは NULL。登録時に省略した任意欄も NULL。PATCH の未指定欄は現在値を維持し、明示 NULL と区別する。例として ` pc-001 ` は `PC-001` と重複する。全角英数字や内部空白は拒否。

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

M2-02 は資産、M2-04 は集計に限定し、FastAPI で明示的なモデル・operation ID・セキュリティ・エラー・ヘッダーを定義する。API ディレクトリで `uv run --locked python -m scripts.export_openapi` の出力を比較し、承認範囲の差分を `docs/openapi.json` に反映。ルートで `npm --prefix apps/web run api:generate`、`./scripts/check-contract.sh` を実行し、生成型を同じ PR に含める。認証固有の Set-Cookie を資産操作に付けない。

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
- 例 `#/assets?q=PC&status=AVAILABLE&page=2&page_size=20`。確定条件をハッシュ内に符号化し、新規検索・クリアは1ページへ。戻る・進むは URL から復元し、復元時に履歴を増やさない。詳細からの一覧復帰も条件を復元。直接詳細を開いた場合は既定の一覧へ。URL に本文・認証情報を置かない。
- 読込中、未登録、該当なし、範囲外、通信失敗、権限不足を区別。検索に再試行、範囲外には先頭への導線。保存中は二重送信を防止。結果不明時は登録なら管理番号で検索、編集なら詳細を再取得し、自動再送しない。
- 編集は取得版と変更欄だけを送る。競合時は同じ本人の画面内に限り入力を保持し、最新値との比較後に本人が再編集する。版の自動差し替えは行わない。版上限なら再送を促さず管理者への連絡を案内する。
- 認証の世代と要求ごとの識別子を持ち、遷移・検索更新時は旧取得を中止、遅着応答を無視する。ログアウト開始・401・本人切替・失効時は世代を進め、一覧、詳細、集計、検索履歴のアプリ内控え、編集中の値、エラー、CSRF を破棄し、保護画面をアンマウントする。別タブの変更やページ復帰時にも再確認する。現在のハッシュを置換し、旧履歴から戻っても前利用者のデータを復元しない。履歴エントリには資格情報を含まない世代識別子だけを付け、世代が異なる履歴の検索条件を再送しない。履歴に検索語が残り得るため機密情報を検索に使わない。ブラウザの永続ストレージには保護データを保存しない。通信中止はサーバー側の取消を保証しない。
- ラベル・必須表示・エラー関連付け・ライブ通知を提供。遷移後は見出し、入力不備では最初のエラー項目へフォーカス。キーボード操作、フォーカス表示、コントラスト、文字による状態表示を確認する。狭い画面は操作部を折り返し、表の横スクロールは表内に限定する。

## 実装の境界

M2-02 は apps/api 配下の assets、API ルーター、既存共通境界、監査定義、Alembic、試験と生成契約が対象。M2-03 は apps/web の App、認証状態、ナビ、資産画面と試験。M2-04 は両側のダッシュボードと総合確認。M2-01 ではこれらを変更しない。

M3 の貸出者は MEMBER の詳細で他人の氏名・メールを取得も出力もせず、他人への貸出有無のみ示す。M4 は監査閲覧と CSV 詳細（D-05 の残り）を確定する。M5 の本番相当検証、[M1 の受容事項](m1-08-verification.md#後続工程への引継ぎ)を維持する。
