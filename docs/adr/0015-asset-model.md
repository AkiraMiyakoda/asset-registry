# ADR-0015 資産の識別・保存・編集競合

- 状態 採択
- 根拠　[仕様 v0.1.0](../specification.md) 第3・5・8節、D-05、FR-004〜006、NFR-004、AC-03
- 関連　[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15)、[ADR-0004](0004-database-persistence.md)、[ADR-0012](0012-internal-uuid.md)、[ADR-0016](0016-asset-api-audit.md)

## 背景と選択肢

管理番号は表示・検索と将来の CSV 登録で共有する。管理番号を参照キーにすると入力規則が貸出モデルに波及するため、内部参照は既存の UUIDv4 を継続する。重複の事前照会だけでは並行登録を防げない。正規化済みの値に DB 一意制約を設ける。状態は PostgreSQL ENUM も比較し、既存テーブルと同じ手順で制約を移行・検査できる text と CHECK を選ぶ。

## 保存と権限

M2-02 で `0002_auth` に続く `0003_assets` を追加する。SQLAlchemy Core の `Table` を既存の `Base.metadata` に登録し、Alembic 環境から認証・資産両方の定義を読み込む。過去のリビジョンを編集しない。

| asset_registry.assets | PostgreSQL | NULL | DB 側の保証 |
| --- | --- | --- | --- |
| id | uuid | 不可 | 主キー。Python が UUIDv4 を発行 |
| asset_code | varchar(40) COLLATE "C" | 不可 | `assets_asset_code_unique` と `^[A-Z0-9_-]{1,40}$` の CHECK |
| name / category | varchar(120) / varchar(80) | 不可 | それぞれ `btrim(列) <> ''` |
| manufacturer / model / serial_number | 各 varchar(120) | 可 | シリアル番号の重複可 |
| notes | varchar(2000) | 可 | 改行可 |
| status | text | 不可 | 既定 AVAILABLE。AVAILABLE、ON_LOAN、MAINTENANCE、RETIRED のみ |
| version | bigint | 不可 | 既定1。下記の範囲を CHECK |
| created_at / updated_at | 各 timestamptz | 不可 | 作成時は同じ文の `statement_timestamp()`、変更時は updated_at のみ DB 時刻で更新 |

アプリは [入力規則](../m2-01-design.md#入力規則)を保存前に適用する。DB は正規形の管理番号、型・長さ・必須・状態・版の範囲を保護する。[空白境界の共通例](../m2-01-design.md#入力規則)に従い、Web の trim() を正本にしない。通常の btrim は半角空白を対象とし、Unicode 空白の判定・任意欄の NULL 化・版の増分・監査との対応はアプリの責務。DB の uuid 型だけでは発行方式を保証しない。

`asset_migrator` が移行を行い、`asset_app` には SELECT、INSERT（id、asset_code、編集可能な6列）、UPDATE（編集可能な6列、version、updated_at）のみを付与する。広い表単位の書き込み権限を併用しない。新規状態は DB 既定値。管理番号の更新、状態の直接指定・変更、DELETE、TRUNCATE は許可しない。除籍済みも行を保持して再利用を防ぐ。管理ロールでの物理削除は運用対象外。

主キーと一意索引を使い、カテゴリ一致には `(category, asset_code, id)` を設ける。`(status, asset_code, id)` は4状態の偏りを含む実測で効果がある場合のみ採用する。先頭にワイルドカードを含む検索の高速化をこれらの索引に期待しない。

## version の補足設計

JSON 整数を採用する。PostgreSQL bigint の正側上限は 2^63−1、Python int は任意精度だが、TypeScript の number と往復できる安全整数に合わせ、**1〜9,007,199,254,740,991（2^53−1）** を共通範囲とする。文字列化はより大きな値に対応できるが、既存の正整数要件と生成型の一貫性を優先する。

- DB CHECK、OpenAPI integer の minimum・maximum、API の厳格な整数検証を併用。Python で JSON の整数トークンだけを受け入れ、真偽値、文字列、小数・指数表記（1.0、1e0 を含む）、範囲外は422。API が応答も範囲内の整数で生成する。
- M201-04 — Web は JSON デコード後の number に `Number.isSafeInteger(version) && version > 0` を課す。不適合なら編集・再送を止め、再取得を案内する。デコード時に 1.0 や 1.0000000000000001 が 1 になる場合、元の表現や丸めを判別できない。元の数値字句の完全な検査は保証しない。文字列化や追加パーサーは採用しない。
- ADMIN は全4状態で基本情報を訂正できる。資産行を保護し、現行版との不一致は変更内容によらず409。版一致かつ正規化後に差がなければ上限でも200、書き込み・監査なし。
- 実変更は `WHERE id = :id AND version = :expected` で更新し、版を1増やす。上限到達済みなら加算前に409 `ASSET_VERSION_LIMIT`。巻き戻し・循環・自動再試行をせず、以後の更新には別途契約・移行判断が必要。M3 の状態変更でも同じ版を進める。

## 影響と検証

空 DB と既存認証データのある DB の両方で upgrade、head・準備確認、列権限と既存データ保持を検証する。監査制約の移行は ADR-0016 と一体で行う。downgrade は書き込みを止め、同一移行トランザクションで対象表を保護し、資産行または資産監査があれば拒否。空の場合のみ旧監査制約に戻し資産表を除去する。データがある場合は前方修正または承認済み復元を選ぶ。

M3 の loans.asset_id は assets.id を参照し、有効貸出は資産ごとの部分一意索引で保護する。M4 の新規一括登録も同じ入力規則・一意制約を使う。[試験計画](../test-strategy.md#m2-資産管理の検証計画)で競合と境界を確認する。

## 承認記録

2026-12-28、管理者が D-M2-01〜05、全状態での基本情報訂正と文書整備を承認。数値の上限・到達時の応答と Web の検査範囲を含め、[第2回独立設計レビュー後の最終承認](../m2-01-design.md#人間による最終承認)で本 ADR を正式採択した。DB 制約と API・Web の境界試験は後続工程で行う。

## M3-01 の補足

上記はM2の採択内容として保持する。2026-12-30、管理者は[ADR-0017](0017-loan-model.md)の次の限定変更を設計方針として承認した。この時点では独立設計レビュー・最終承認前。

- M3で業務操作による遷移を保存するため、asset_appの資産更新列にstatusのみを追加する。登録時の状態指定、一般編集での状態変更、管理番号の変更・再利用、物理削除は禁止のまま。直接SQLに業務遷移の保証は及ばない。
- 全状態での基本訂正と共有版を維持し、変更後がON_LOANまたはMAINTENANCEなら終了に1版を残す。上限Lに対し現行版L−1での貸出・開始と両状態での実編集を409で拒否し、返却・終了・許可された除籍には最後の版を使える。同版無変更は加算・監査なし。詳細は[境界表](../m3-01-design.md#終了用の版予約)を参照。

2026-12-30、管理者は[第2回独立設計レビュー](../reviews/m3-01-summary.md#第2回)後に上記の補足を[最終承認](../m3-01-design.md#人間による最終承認)し、ADR-0017を正式採択した。限定変更の実装はM3-02に残り、現行DB権限・APIは未変更。
