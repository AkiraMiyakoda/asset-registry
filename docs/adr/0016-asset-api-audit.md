# ADR-0016 資産 API の一貫性・権限と業務監査

- 状態　提案中（設計方針は承認済み、補足設計を含む文書は独立レビュー待ち）
- 根拠　[仕様 v0.1.0](../specification.md) 第4.1・5〜7節、FR-004〜006・011・014、NFR-002〜004・007・011、AC-02〜04・08・11
- 関連　[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15)、[ADR-0006](0006-api-contract.md)、[ADR-0013](0013-auth-operation.md)、[ADR-0014](0014-authorization.md)、[ADR-0015](0015-asset-model.md)

## 背景と選択肢

READ COMMITTED で件数とページを別々に取得すると、その間の登録で不一致が生じる。分離レベルを上げると M1 の待機後の再検証にも影響するため、一覧だけを単一 SQL にまとめる。監査を別トランザクションにすると記録の欠落や操作の誤記録が起こり得る。既存の追加専用表に、業務更新と同じ接続で INSERT する。値の全履歴の保存は自由入力の複製を増やすため採用しない。

## 読み取り

[各操作の Permission](../m2-01-design.md#業務-api-の契約案)を `authorized_read()` に渡す。本人行共有保護、認証・権限確認、対象取得、応答値確定、終了直前の DB 時刻による再検証まで同一接続で行う。失効時は取得結果を破棄。接続解放後に遅延取得しない。

一覧は共通の絞り込みを CTE に置く。以下は単一文の構造を示す。実装では列と述語を明示し、入力はバインドする。

```sql
WITH filtered AS (
    SELECT id, asset_code, name, category, status, updated_at
    FROM asset_registry.assets
    WHERE /* 共通の検索条件。条件なしなら TRUE */ TRUE
), totals AS (
    SELECT count(*) AS total FROM filtered
), page_rows AS (
    SELECT * FROM filtered ORDER BY asset_code, id LIMIT :limit OFFSET :offset
)
SELECT totals.total, p.*
FROM totals LEFT JOIN page_rows AS p ON TRUE
ORDER BY p.asset_code, p.id
```

外側も順序を指定する。p.id が NULL の行は items に含めない。0件・範囲外でも total を返せる。保証は要求ごとのスナップショットに限り、ページ移動の間に確定した変更は次の要求に反映される。ダッシュボードは同一文の全件 COUNT と4状態の条件付き COUNT を用いる。

## 書き込み

既存の `authorized_write()` を単一ユーザー操作に使う。本人行 → 資産行の順を守る。入力由来の actor、架空の owner、本人性用 `owner_under_lock` の流用を禁止する。将来の複数人操作では ADR-0014 の全関係ユーザー先行順を守る。

1. HTTP 境界で既存の同一オリジン検証を行う。認証サービスで本人行保護後にセッション・CSRF・現在ロールと Permission を検証し、初回のセッション ID と Principal を保持する。権限不足なら対象の有無を開示しない。
2. 資産専用の書き込みで同じ接続を使う再確認処理を共通化する。新しい SQL 文で初回と同一のセッション ID、DB 時刻での有効期限、有効ユーザー、認証版、CSRF、Principal の同一性、対象操作の権限を再評価する。認証済み操作中に別の本人へ切り替えない。認証サービスの既存検査を再利用し、認証 API 自身の失効処理は変更しない。
3. 登録は `ON CONFLICT ON CONSTRAINT assets_asset_code_unique DO NOTHING RETURNING ...` を用いる案。競合待機後は行の有無を判定する前に再確認する。未挿入なら409。登録の INSERT は DB 既定列を省き、競合の有無にかかわらず同一接続で再確認する。他の制約エラーを管理番号重複に変換しない。
4. 編集は対象を `FOR UPDATE` で保護し、待機後に再確認してから不存在、版、実変更の順で判定する。版条件付き UPDATE の結果が0行なら競合。状態による基本情報の訂正制限は設けない。
5. 実変更時は監査を追加。応答値を確定し、監査の待機を含めた**最後の DB 操作としてコミット直前に再確認**する。変更なしの応答にも終了時検査を適用。拒否、監査失敗、タイムアウトは例外をトランザクションの外まで伝えて全体を取り消す。成功時のみ一度コミットして応答する。確定後の失効による遡及取消は保証しない。

本人行を先に保護した処理と、先に確定した失効の両順序を試験する。ロック保持中に外部通信は行わない。

## 監査の許可表

`0003_assets` で既存の操作・対象の個別 CHECK を、次の組だけを許可する条件へ移行する。SQLAlchemy の定義も合わせる。共通接頭辞だけで許可しない。CHECK が UNKNOWN を通さないよう、値を要求する列には IS NOT NULL、空を要求する列には IS NULL を明示する。

| action | target_type | target_id | actor_id |
| --- | --- | --- | --- |
| auth.login_succeeded、auth.logout、auth.password_changed、auth.password_change_failed | user | 本人 UUID | 同じ本人 UUID |
| auth.bootstrap_admin | user | 作成した UUID | NULL |
| auth.login_failed、auth.login_limited | unknown | NULL | NULL |
| asset.created、asset.updated | asset | 資産 UUID | 実行者 UUID |

既存の認証イベント生成経路・details を維持する。移行前に既存行との適合を検査し、不一致なら移行を中止して管理者判断を求める。過去ログを修正・削除しない。通常ロールは監査 INSERT のみ。既存の認証用 `audit()` は auth 接頭辞と対象が固定されているため、資産用の追加処理を分ける。暗黙の RETURNING を使わない。

- 共通列は UUIDv4、実行者、操作、対象、DB 時刻、サーバー採番の request_id。actor_id は既存 FK、対象は多態参照のため資産 INSERT / UPDATE が返した ID を使う。
- 登録の details は初期 status・version、編集は差のある許可列名の一覧 changed_fields、previous_version、new_version のみ。変更前後の値を復元する履歴ではない。資産名・備考・シリアル番号等の値、資格情報、リクエスト原文を複製しない。
- 成功した実変更1回につき1件。変更なし・重複・入力不備・拒否・失敗で業務成功監査を残さない。失敗の観測は request_id、ルートひな型、メソッド、ステータス、処理時間に限定。検索語やクエリ原文もアクセスログに出さない。

## 影響と検証

[契約案](../m2-01-design.md)の JSON 容量・項目別エラーは認証の8 KiB、Cookie・CSRF 契約を維持する。業務 JSON だけを64 KiB とする。業務実装前に OpenAPI を変更しない。[実 DB 試験](../test-strategy.md#m2-資産管理の検証計画)で並行性、監査の組、不整合時の取消、既存認証の回帰を確認する。

## 承認記録

2026-12-28、管理者が D-M2-06〜10、待機後と確定前の共通再確認、追加専用監査の維持を承認。SQL 形状と監査制約の詳細は設計レビュー対象。実装・移行は未実施。
