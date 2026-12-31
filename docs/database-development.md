# ローカルのデータベース開発手順

対象は [M1-03](development-plan.md#m1-1-の進捗) のローカル環境。Compose の起動順序と権限分離は [ADR-0004](adr/0004-database-persistence.md) と [ADR-0009](adr/0009-containers-environments.md) に従う。

## 設定と起動

Docker Engine、Compose、設定生成用の `python3` を用意し、リポジトリのルートで実行する。初回のみ、次のコマンドで追跡対象外の `.env` を作る。すでに同名のファイルがある場合は既存の値を確認する。

```sh
(umask 077; python3 - <<'PY'
from pathlib import Path
from secrets import token_hex

settings = Path(".env.example").read_text()
for name in ("POSTGRES_ADMIN_PASSWORD", "POSTGRES_MIGRATION_PASSWORD", "POSTGRES_APP_PASSWORD"):
    settings = settings.replace(name + "=\n", name + "=" + token_hex(32) + "\n")
with Path(".env").open("x") as file:
    file.write(settings)
PY
)
docker compose config --quiet
docker compose build
docker compose up -d --wait
```

`WEB_PORT` の既定値は 5173。競合する場合は `.env` で未使用のポートへ変更する。ホストに公開するのはループバックの Web ポートだけ。Vite が `/healthz` と `/api/v1` を内部 API に転送する。`/readyz` は API コンテナ内から確認する。JS へ資格情報を渡さない。

DB は PostgreSQL 18 の名前付きボリュームを `/var/lib/postgresql` にマウントする。DB の TCP ヘルスチェックが成功すると `migrate` が `alembic upgrade head` を一回実行し、正常終了後に API が起動する。開発用の Web と API は非 root で動作し、DB の公式イメージは初期化後に postgres ユーザーで稼働する。公開デモの構成は別途定義する。

```sh
docker compose ps --all
docker compose logs db migrate api web
curl -fsS http://127.0.0.1:5173/healthz
docker compose exec api python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/readyz").read().decode())'
docker compose stop
```

`docker compose stop` や、ボリューム削除オプションを伴わない `docker compose down` で名前付きボリュームは保持される。

## 接続権限とトランザクション

| ロール | 用途 |
| --- | --- |
| `postgres` | DB の初期化と運用管理。API や移行ジョブには資格情報を渡さない |
| `asset_migrator` | `asset_registry` と `migration` スキーマの所有者。Alembic を実行する |
| `asset_app` | API の実行用。アプリ用スキーマへの USAGE と移行履歴の読み取りを持つ。後続の移行で必要な業務テーブル権限を個別に付与する |

Compose は環境ごとの秘密を各サービスにファイルとして渡す。初回起動時のみ、DB は初期スクリプトからロールとスキーマを作成する。既存ボリュームで `.env` の値や DB 名を変えても再初期化は行われない。パスワード変更は管理接続で実施し、対応する秘密とサービスを合わせて更新する。初回スクリプトが失敗した場合は API を起動せず、DB と移行ログで原因を確認する。既存データのあるボリュームの初期化や削除は個別に承認する。

接続時のタイムゾーンは UTC。API は起動時に同期 Engine とセッションファクトリを作り、停止時に Engine を破棄する。後続の書き込みユースケースは `request.app.state.database_sessions.begin()` から得たセッションで一つの処理を囲み、成功時にコミット、例外時にロールバックし、終了時に閉じる。永続化側で独立にコミットしない。テストは別 Compose プロジェクトと使い捨ての資格情報を使い、共有するホストでは `WEB_PORT` も分ける。

`/healthz` は DB から独立して 200 を返す。内部の `/readyz` は DB 接続、`SELECT 1`、適用済みリビジョンとイメージ内の Alembic heads の一致を確認する。同じ API ワーカーで確認が進行中の場合、最初の要求を含め最大16件まで結果を共有する。確認成功時は待機者に 200 を返し、確認失敗、待機上限超過、待機期限超過、終了処理中は 503 と `{"status":"unavailable"}` を返す。接続値や例外の内容は応答に含めない。

### タイムアウトと障害時の運用

| 設定 | 値 | 適用範囲 |
| --- | --- | --- |
| libpq `connect_timeout` | 2秒 | 新規接続を確立する処理。確立済み接続からの応答待ちには適用されない |
| SQLAlchemy `pool_timeout` | 2秒 | API・移行 Engine の空き接続を待つ時間。接続取得後の I/O を中断しない。準備確認は `NullPool` を使用 |
| API・準備確認の `statement_timeout` | 2秒 | PostgreSQL が受け取った SQL 文の処理。DB プロセス自体が停止中の場合や、応答をクライアントが受信できない場合の期限にはならない |
| TCP の keepalive・再送期限 | OS・libpq の既定 | ピアへの到達性や未確認データの検出。OS が TCP に応答し続ける状態で PostgreSQL だけが沈黙する条件を、準備確認の期限として扱えない |
| `/readyz` の実行・待機期限 | プローブ実行は4秒、各要求の待機は5秒、応答目標は5秒以内 | プロセス起動・接続・問い合わせに4秒、通常の OS スケジューリング下での強制終了と回収に1秒を見込む。OS 側の回収が遅延する場合も含めた絶対期限ではない。Compose の HTTP 確認は8秒で打ち切る |
| 移行の `MIGRATION_STATEMENT_TIMEOUT_MS` | 300000（5分） | Alembic 接続の SQL 文ごとの期限。初期の DDL や小規模な補正作業に余裕を持たせる |
| 移行の `MIGRATION_LOCK_TIMEOUT_MS` | 5000（5秒） | Alembic 接続でのロック取得ごとの期限。競合時に早めに失敗し、他の処理を長時間待たせない |

準備確認は API の接続プールから分離し、API ワーカーごとに最大1件の子プロセスで同期 SQLAlchemy を実行する。接続は使い捨てで、成功・失敗時は閉じる。実行期限を超えた場合は管理タスクが子を強制終了して回収する。OS が子のソケットを閉じるため、異常な接続は業務用プールへ戻らない。DB 側が一時停止している場合は、復帰後に切断を検知してセッションを終了する。個々の HTTP 要求のキャンセルや待機期限切れでは共有プローブを中断しない。回収が遅れている間は後続の子を起動しない。完了した結果はキャッシュしない。[ADR-0011 の提案](adr/0011-readiness-probe.md)を参照する。

Psycopg のキャンセルは別途 DB にキャンセルを届ける必要があり、無応答時の終了期限として採用しなかった。プール接続の無効化は、同期 I/O が戻ってから異常接続を破棄する用途に適する。準備確認では接続を共有せず、期限時に実行主体ごと終了できる方式を採用した。HTTP 応答だけを打ち切るスレッド方式は、応答後も DB I/O を保持するため採用しなかった。採択済みの同期 SQLAlchemy 構成は API と移行ジョブの両方で維持している。[libpq の接続パラメータ](https://www.postgresql.org/docs/18/libpq-connect.html)、[PostgreSQL の statement・lock 設定](https://www.postgresql.org/docs/18/runtime-config-client.html)、[SQLAlchemy のプール設定](https://docs.sqlalchemy.org/en/21/core/pooling.html)、[Psycopg の接続とキャンセル](https://www.psycopg.org/psycopg3/docs/api/connections.html)、[Python のサブプロセス管理](https://docs.python.org/3.14/library/asyncio-subprocess.html)。

`Readiness waiter limit reached` は待機枠不足、`Database readiness probe did not pass` は共有プローブが準備完了を確認できなかった場合のログ。`/healthz` が 200 で `/readyz` が 503 の場合は、これらを区別して `docker compose ps` と `docker compose logs db migrate api` を確認する。DB と通信が回復し、`alembic current --check-heads` が成功した後は準備確認が自動で回復する。連続する 503 を解消するためだけにボリュームを削除したり、期限を延長したりしない。

## マイグレーション

初期リビジョン `0001` は業務テーブルを作らず、移行履歴の基点として `migration.alembic_version` に記録する。ローカルでは以下のコマンドで適用・確認する。

```sh
docker compose run --rm migrate alembic upgrade head
docker compose run --rm migrate alembic current --check-heads
docker compose run --rm migrate alembic history --verbose
```

ORM モデルを追加する段階では、モデルを Alembic の `Base.metadata` に登録してから、自動生成した差分をレビューする。Compose のイメージ内で生成した改訂を残す場合は、専用の一時マウントを明示してから実行する。以下の例は隔離 DB のあるローカル Linux 環境向け。

```sh
docker compose run --rm --user "$(id -u):$(id -g)" \
  --volume "$PWD/apps/api/migrations/versions:/app/migrations/versions" \
  migrate alembic revision --autogenerate -m "describe change"
```

### 移行の実行

現行 head は `0005_user_management`。旧 API と新 API の混在を避ける。書き込みを停止し、既存環境ではバックアップと復旧手順を確認してから、更新した移行イメージで `docker compose run --rm migrate alembic upgrade head` を実行する。`docker compose run --rm migrate alembic current` の head と API 再起動後の `/readyz` を確認する。初回起動では Compose の移行ジョブが適用する。

[0005の実測と制限](m3-06-stage-2.md)。移行ロールで実行し、旧書込みを停止したまま6表の件数・既存列・参照、監査制約、列権限を移行前の記録と突合する。旧headに認証版上限、利用者ありで有効ADMIN不在、制約・権限の逸脱があれば切替を中止し保守判断を求める。既存ユーザーの初期編集トークンは移行時に発行。新規の初期管理者は更新後のCLIを使う。

0004への降格前にも新しい書込元をすべて止め、保留中の要求がないことを管理者が確認する。仮資格・新監査・新形式の本人変更またはCLI監査・管理枠・認証版終端などを検出した場合は降格を中止する。履歴の削除や直接SQLによる補正を避け、前方修正または承認済みバックアップ復元を判断する。降格可能時も編集値は失われ、再適用では別の値を発行する。旧版と新版を混在させない。

旧 head `0003_assets` では [ADR-0015](adr/0015-asset-model.md) の列権限を使い、asset_app の資産操作を参照、登録、基本情報・版・更新日時の更新に限定する。既存監査が [ADR-0016](adr/0016-asset-api-audit.md) の許可表に合わない場合は移行が取り消される。履歴を書き換えず原因を調べ、管理者に対応を確認する。

[ADR-0017](adr/0017-loan-model.md) の移行では既存資産と監査を排他保護する。ON_LOAN、上限版の MAINTENANCE、旧監査9組に合わないデータがあれば中断する。失敗時は head とデータを照合し、履歴を推測せず管理者に報告する。新 head で asset_app に追加するのは assets の UPDATE(status)、loans の SELECT、貸出5列の INSERT と返却2列の UPDATE。直接 SQL での状態変更は業務上の整合性を保証しない。

`0003_assets` への巻き戻しでは資産・監査・貸出を排他保護し、返却済みを含む貸出、新5監査、ON_LOAN、旧監査制約違反があれば拒否する。拒否時に行を消して再試行しない。前方修正または承認済みの復元を選択する。

`0002_auth` への巻き戻しは同一トランザクションで assets と audit_logs を排他保護し、資産行または資産監査があれば拒否する。両方が空の場合のみ資産表を削除し旧監査制約を復元する。データがあれば前方修正か承認済み復元を選ぶ。

ダウングレードは隔離 DB で先に確認する。通常の停止・再起動にダウングレードは不要。`0002_auth` からの `alembic downgrade base` はユーザーまたは監査記録が存在すると拒否される。どちらも存在しない場合は認証関連の4テーブル（監査、試行制限、セッション、ユーザー）を削除して基点の記録も戻す。初期化スクリプトが作成したロール・スキーマは残る。業務データが入る段階では、互換性のある段階的変更を優先し、破壊的変更や復旧操作はバックアップと検証結果を確認してから承認を得る。

デモ・運用環境では API 起動時の自動移行から分離し、配備ごとに移行用資格情報を持つ単一ジョブで実行する。移行失敗時は API を切り替えず、前方修正または検証済みの復元手順を選ぶ。公開環境での実行と復元演習は後続タスク。

移行の期限は正のミリ秒値で設定する。長い DDL やデータ移行は、検証環境でデータ量・実行時間・競合を測り、分割や保守時間帯を検討してから、そのジョブだけ `MIGRATION_STATEMENT_TIMEOUT_MS` と `MIGRATION_LOCK_TIMEOUT_MS` を調整する。たとえば `docker compose run --rm -e MIGRATION_STATEMENT_TIMEOUT_MS=600000 -e MIGRATION_LOCK_TIMEOUT_MS=5000 migrate alembic upgrade head` で指定できる。`statement_timeout` は文単位であり、移行ジョブ全体の期限ではない。トランザクションを維持できない操作を将来導入する場合は、失敗時の復旧方法を改訂レビューに含める。競合または期限で中断した場合は、対象リビジョンと DB の状態を確認してから再実行する。

## 検証記録

以下は M1-03 当時（移行先は `0001`）の記録。認証追加後の状態は[認証基盤の検証記録](m1-05-verification.md)を参照する。

Linux x86_64、Docker Engine 29.10.2、Compose 5.8.1 で実施した。ビルドは検証用プロジェクト `asset-m103-build` で行い、起動時は一時 env ファイル、専用ネットワーク・名前付きボリューム、ホストポート 15173 を使用した。

| 確認 | 実行したコマンド・手順 | 結果 |
| --- | --- | --- |
| Compose 起動 | `docker compose --env-file .env.example config --quiet`、`docker compose --env-file .env.example -p asset-m103-build build`、一時 env ファイルで `up -d --no-build --wait` | 4サービスのイメージをビルドし、新規ボリュームで DB 準備完了、移行の正常終了、API と Web の起動を確認 |
| DB・実行権限 | Compose 内で `psql`、`id -u`、`docker inspect`、SQLAlchemy の `sessionmaker.begin()` を使った隔離検証 | PostgreSQL 18.7、UTC、管理・移行・アプリの権限分離、DB ポート未公開、非 root の実行を確認。SQL 例外後のロールバックと接続の再利用が成功 |
| 移行 | `docker compose run --rm --no-deps -T migrate alembic current --check-heads`、`history --verbose`、`upgrade head`、`downgrade base` | 初回・再適用・ダウングレード後の再適用が成功。期待リビジョンがない間は `/readyz` が 503。未知のロールで移行が失敗してもリビジョンは進まなかった |
| 移行の生成・失敗 | 移行イメージ内の一時ディレクトリで `alembic.command.revision(..., autogenerate=True)` と `command.upgrade(..., "head")` | 空メタデータから改訂を生成。テーブル作成後に意図的な SQL エラーを起こし、DDL とリビジョンのロールバックを確認。検証用改訂はリポジトリに含めていない |
| DB 異常系・永続化 | `docker compose stop db` と `start db`、全サービスの `stop` と `up -d --no-build --wait`、別の API インスタンスに無効な DB ユーザーを指定 | DB 停止中も `/healthz` は 200、`/readyz` は 503、再起動後は 200。無効な DB ユーザーでも応答は状態のみ。隔離した検証データは DB 単体と全サービスの停止・再起動後に残った |
| M1-02 回帰 | `uv sync --locked`、`npm --prefix apps/web ci`、`npm --prefix apps/web run check`、ホストで Uvicorn と Vite を起動 | 型検査・本番ビルド・ホストの起動が成功。既存の Python 依存バージョンと npm ロックに変更なし |
| ブラウザ・契約 | Linux x86_64 のヘッドレス Chrome、API の `/openapi.json` を取得、README の生成コマンドを2回実行して `diff -u` | Web の接続成功と API 停止時の失敗表示を確認。実行時の JSON と契約は同内容。再生成2回は正本とバイト単位で一致 |

検証用サービスは停止済みで、検証用ボリュームは保持している。Safari／iOS、Linux x86_64 以外の初回導入、ネットワークが無応答のまま通信だけを維持する場合の実測、専用ツールによる秘密情報検査、公開環境での移行・復元演習、独立レビューは未実施。

## 認証を有効にする

`0002_auth` はユーザー、セッション、試行制限、追加専用の監査テーブルを作る。公開運用の前に現行リビジョンと復元手順を確認してから単独の移行ジョブで適用する。ユーザーまたは監査が存在する状態では通常のダウングレードを拒否する。

ローカルでは `compose.auth.yaml` を追加する。鍵の生成には `openssl` を使う。鍵ディレクトリはリポジトリ外に作り、所有者だけが辿れる権限にする。3種類の鍵を個別に生成し、同じ環境の全ワーカーに同じファイルを読み取り専用で渡す。ファイルは32バイトの生値。コンテナUIDが読めることを確認し、値をログや環境変数に貼り付けない。

```sh
umask 077
export AUTH_KEY_DIR="$(mktemp -d)"
for purpose in limit csrf audit; do
  openssl rand -out "$AUTH_KEY_DIR/$purpose" 32
  chmod 0444 "$AUTH_KEY_DIR/$purpose"
done
export AUTH_MODE=local
export AUTH_ORIGIN=http://127.0.0.1:5173
docker compose -f compose.yaml -f compose.auth.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.auth.yaml run --rm --no-deps migrate python -m app.cli.bootstrap_admin
```

停止時も同じシェルで `docker compose -f compose.yaml -f compose.auth.yaml stop` を使う。同じ設定・鍵を保持し、同じファイル指定で `stop` を `up -d --no-build --wait` に置き換えると再起動できる。初期管理者の再作成は不要。

本人が安全なTTYでメール・表示名・非表示のパスワードを入力する。初期作成と監査は同時に確定し、既存ユーザーを検出した場合は追加しない。移行ロールの権限を使うため運用者に実行を限定する。通常APIに移行ロール資格情報を配らない。

本番モードにはHTTPSオリジンと3つの有効な鍵が必要。固定の安全でない代替鍵は用意しない。現在のコンテナは転送ヘッダーを使わず直接接続元で制限する。共有プロキシ経由では同じ送信元枠になるため、本番で接続元を分離する場合は信頼境界と転送元取得を別途検証する。

鍵は環境と用途ごとに分離する。交換時は全ワーカーの設定をそろえて入れ替える。制限鍵を交換すると旧アカウント・接続元枠には到達せず、固定の全体枠は維持し、旧キー行は期限後に回収する。CSRF鍵を交換した場合はクライアントが専用APIから値を再取得する。監査鍵の世代間の値は相互に照合できない。期限切れ制限枠、猶予期間を過ぎたセッションは単発の運用コマンド `docker compose run --rm --no-deps migrate python -m app.cli.prune_auth` で各500件ずつ整理する。

### ブラウザーでの認証操作

認証画面は同一オリジンのタブ間で操作を調整するために Web Locks API を使う。HTTPS、またはローカル開発でブラウザーが安全と扱うループバックのHTTPを利用する。CIの対応ブラウザーは Chromium。Web Locks が使えない環境では認証操作を止め、利用環境を案内する。
