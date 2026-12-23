# ADR-0004 データベースと永続化

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第3・4.1・5・8・10節、D-05
- 要求 FR-003、FR-004、FR-006〜FR-009、FR-011、FR-012、NFR-004、NFR-005、NFR-010

## 背景と判断が必要な理由

同時貸出と編集競合を防ぎ、状態・履歴・監査を一貫して保存する。選定基準は DB による制約、移行のレビュー容易性、サポート期間、実 DB での再現性。

## 選択肢

- PostgreSQL 18 と SQLAlchemy / Alembic。行ロック、一意制約、部分インデックス、マイグレーションを利用できる。
- PostgreSQL 19。公式サポート対象だが初回公開から日が浅い。18 はドライバーの対応上限として公表されており、保守期間も確保できる。
- SQLite。簡便な単体用途には有効だが、重要な統合テストで PostgreSQL のロック・制約の挙動を代用できない。
- 手書き SQL のみ。DB 固有処理を明示できるが、一般的なマッピングとクエリの重複が増える。

## 提案・判断

PostgreSQL 18.x、SQLAlchemy 2.1.x、Alembic 1.20.x、Psycopg 3.3.x の同期ドライバーを推奨する。PostgreSQL 18 の最終リリース予定は 2030-11-14。SQLAlchemy 2.1.10 は現行系列で Python 3.11 以上、Alembic 1.20.1 は Python 3.10 以上かつ SQLAlchemy 2.0 以上を要求する。Psycopg の対応表は PostgreSQL 18 を含む。SQLAlchemy・Alembic の固定 EOL 日は確認できず、公式の系列と移行情報を追う。

- 書き込みユースケースごとに一つのトランザクションを開き、状態・貸出・監査をまとめてコミットする。失敗時は全体をロールバックする。ルーター、リポジトリ、監査処理は個別にコミットしない。
- PostgreSQL の外部キー・一意・必須制約を使う。有効な貸出の一意性は返却日時が未設定の行に対する資産 ID の部分一意インデックスで保護し、状態変更は資産行をロックして判断し直す。編集は version を条件に更新し、競合は 409 に変換する。
- 貸出先の有効性確認と無効化は同じユーザー行の保護下で行う。最後の ADMIN の無効化・降格は対象行だけのロックに依存せず、ADMIN 集合を変更する操作を共通の DB ロックで直列化して再判定する。ロックの順序・対象と失敗時の扱いは実装前に設計し、並行統合テストで確認する。
- CSV は事前解析後、一つのトランザクション内で制約を再確認して一括登録する。UUIDv4 を候補とし、標準ライブラリによる内部 ID 生成で初期実装を簡潔にする。インデックス局所性が問題になる場合は UUIDv7 を再評価する。

## 影響と検証

アプリ用 DB ロールと移行用ロールを分ける。監査テーブルの通常アプリ権限は必要な参照と追加に絞る。Alembic の自動生成は草案として制約・インデックス・データ移行・復旧手順をレビューする。DB 固有の SQL とロックに依存するため、新規 DB と既存リビジョンからの移行、二重貸出、返却、編集、無効化、CSV の競合と原子性を実 DB で確認する。接続や性能は未検証。保守終了、ホストの対応範囲、実測のクエリ・ロック待ちを見直し条件とする。

## 参考資料

2026-12-23 確認。[PostgreSQL 保守期間](https://www.postgresql.org/support/versioning/)、[部分インデックス](https://www.postgresql.org/docs/18/indexes-partial.html)、[明示ロック](https://www.postgresql.org/docs/18/explicit-locking.html)、[SQLAlchemy リリース系列](https://www.sqlalchemy.org/download.html)、[PostgreSQL 方言](https://docs.sqlalchemy.org/en/21/dialects/postgresql.html)、[SQLAlchemy 2.1.10 メタデータ](https://pypi.org/pypi/sqlalchemy/2.1.10/json)、[Alembic 仕様](https://alembic.sqlalchemy.org/en/latest/front.html)、[Alembic 1.20.1 メタデータ](https://pypi.org/pypi/alembic/1.20.1/json)、[Psycopg 対応表](https://www.psycopg.org/install/)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
