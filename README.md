# Asset Registry

[English](README.en.md)

Asset Registry は、架空の小規模企業で備品の管理と貸出・返却を行う Web アプリケーションと REST API を題材にしたポートフォリオです。要求分析、設計、テスト、レビュー、リリース、運用を通じて、AI を活用したソフトウェア開発の進め方を示します。最終判断は人間の管理者が担います。

2026年12月28日、プロジェクト管理者は第1回独立レビューを確認し、**M1-08 と M1 全体の完了**を承認しました。既存 Linux 上の隔離した新規 clone と GitHub Actions で開発基盤を検証しました。新規 OS での導入は未検証で、管理者はこの制約を受容しています。[検証結果と最終承認](docs/m1-08-verification.md#人間による最終承認)

日本語の Web 画面で API の接続状態を確認できます。認証を有効にすると、ログイン、本人のメールアドレスとセッション有効期限の確認、本人によるパスワード変更、ログアウトができます。API はログイン中の本人情報を返し、認証イベントを監査ログに記録します。初期管理者は対話式 CLI で作成します。

[M1-06 の共通認可基盤](docs/m1-06-verification.md#人間による最終承認)はロール・本人性・対象リソースに基づいて操作を判定します。M1-07 では実 PostgreSQL で認証・認可を検証し、Chromium で ADMIN と MEMBER のログイン、本人パスワード変更、再認証を確認しました。貸出管理と公開デモは後続の予定です。本番相当の HTTPS 終端や Safari・iOS 実機での動作は未検証です。

[M2-02](docs/m2-02-verification.md#人間による最終承認) で資産管理 API を実装しました。資産管理画面とダッシュボードは未実装です。

認証を有効にすると、[資産 API](docs/openapi.json) で ADMIN と MEMBER が一覧・検索・詳細を利用できます。登録と基本情報の訂正は ADMIN 専用です。変更には同一オリジンと CSRF トークンが必要です。編集時は取得した version を指定し、競合時は再取得してください。検索語をアクセスログに残さないため、ホスト起動でも `--no-access-log` を維持してください。

Web は TypeScript・React・Vite、API は Python・FastAPI を使用します。採択済みの設計では、データベースに PostgreSQL、開発環境全体の構成に Docker Compose を使用します。

## Docker Compose で起動

Docker Engine と Compose に加え、初回の設定ファイル作成には `python3`、認証鍵の生成には `openssl` を使います。

ローカル構成は Vite、FastAPI、PostgreSQL 18、一回実行の Alembic 移行ジョブです。[DB 開発手順](docs/database-development.md)に沿って追跡対象外の `.env` に3種類のローカルパスワードを用意してから、次を実行します。

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps --all
```

Web は既定でループバックの 5173 ポートに公開します。ポートが競合する場合は `.env` で `WEB_PORT` を変更してください。停止後も PostgreSQL のボリュームは保持されます。DB ロール、準備状態、移行、復旧は開発手順を参照してください。

起動中に [Web 画面](http://127.0.0.1:5173) で API 接続を確認します。ポートを変更した場合は URL と認証用の `AUTH_ORIGIN` にも反映してください。確認後は `docker compose stop` で停止し、同じ構成を `docker compose up -d --no-build --wait` で再起動できます。

### 認証を試す

既定の Compose 構成では DB 移行を実行しますが、認証は無効です。API への接続に成功すると、認証欄に認証を利用できない旨が表示されます。

[認証を有効にする手順](docs/database-development.md#認証を有効にする)に沿って、3種類の鍵と Web の許可オリジンを設定し、`compose.auth.yaml` を追加して起動します。DB 移行 `0003_assets` の適用を確認し、CLI で初期管理者を作成してください。Web Locks 対応ブラウザで、HTTPS または `http://127.0.0.1:5173` などの安全とみなされるループバックアドレスを使います。

## コンテナを使わないローカル開発

Web と API を単独で起動する手順です。DB 設定がない場合も `/healthz` は利用でき、`/readyz` は準備未完了を返します。

Node.js **24.24.0**、npm **11.21.3**、CPython **3.14.11**、uv **0.13.9** を使用します。Node.js は `.node-version`、Python は `apps/api/.python-version` で固定しています。

`.node-version` は必要なバージョンを示すファイルです。`npm ci` の前に、使用する端末でバージョン管理ツールから Node.js 24.24.0 を選ぶか、展開した Node.js 24.24.0 の `bin` を PATH の先頭に追加します。パスは実際の展開先に置き換えてください。

```sh
export PATH="/path/to/node-v24.24.0/bin:$PATH"
node --version  # v24.24.0
npm --version   # 11.21.3
```

`EBADENGINE` が出た場合は、エラーの `Actual` と上のバージョンを照合します。Web を別の端末で起動する場合は、その端末でも同じバージョンを選択します。

### Python の導入

Linux x86_64（glibc）では [uv 0.13.9](https://github.com/astral-sh/uv/releases/tag/0.13.9) の `uv-x86_64-unknown-linux-gnu.tar.gz` を展開し、`uv` のあるディレクトリを PATH の先頭に追加できます。

`uv --version` で 0.13.9 を確認し、`uv python install 3.14.11` を試します。この uv の配布カタログに対象ビルドがない場合は `No download found` になります。Linux x86_64（glibc）では、[Astral の配布アーカイブ](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)を取得して展開できます。

```sh
python_dir=$(mktemp -d)
curl -fL https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz -o "$python_dir/cpython.tar.gz"
printf '%s  %s\n' a4077fcbc4043af06bde0e6739bacc660dcbacb52d39d0f69287031f6113d018 "$python_dir/cpython.tar.gz" | sha256sum -c - &&
  tar -xzf "$python_dir/cpython.tar.gz" -C "$python_dir"
"$python_dir/python/bin/python3.14" --version  # Python 3.14.11
export PATH="$python_dir/python/bin:$PATH"
```

他の OS・CPU では同リリースの対応アーカイブか、[Python 公式の 3.14.11](https://www.python.org/downloads/release/python-31411/) を使います。実行ファイルで `--version` を確認して PATH に追加するか、`apps/api` で `uv sync --locked --python /path/to/python3.14` と指定してください。依存の導入後は `(cd apps/api && uv run --locked python --version)` が `Python 3.14.11` を表示することを確認します。

リポジトリのルートから、ロックファイルを使って依存関係をインストールします。

```sh
npm --prefix apps/web ci
(cd apps/api && uv sync --locked)
```

リポジトリのルートから、API と Web の開発サーバーを別々の端末で起動します。

```sh
(cd apps/api && uv run --locked uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000)
```

```sh
npm --prefix apps/web run dev
```

[Web 画面](http://127.0.0.1:5173/)を開くと、接続中の表示に続いて API の接続結果が表示されます。Web と API を起動したまま、別の端末で次の応答を確認します。Vite は同一オリジンの `/healthz` と `/api/v1` 以下へのリクエストを API に転送します。

```sh
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/openapi.json
```

ヘルスチェックは `{"status":"ok"}`、OpenAPI は JSON を返します。両方を確認したら、API だけを停止し、Web 画面を再読み込みして通信失敗の表示を確認します。

API 起動時は OpenAPI JSON を取得できます。無効にするには、API プロセスの環境変数に `ASSET_REGISTRY_OPENAPI_ENABLED=false` を設定します。設定は[環境変数の例](apps/api/.env.example)を参照してください。

### 型検査とビルド

```sh
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

型検査とビルドをまとめて実行するには `npm --prefix apps/web run check` を使います。成果物の出力先は `apps/web/dist/` です。Vite の開発サーバー以外で配信する場合は、同一オリジンの `/healthz` と `/api/v1` 以下を API に転送します。

### OpenAPI 契約

[正本](docs/openapi.json)を実装と比較するには、リポジトリのルートで次を実行します。サーバーの起動は不要です。キーをソートした JSON を出力し、差分がなければ `diff` は何も表示しません。

```sh
contract=$(mktemp)
(cd apps/api && uv run --locked python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))') > "$contract" &&
  diff -u docs/openapi.json "$contract"
```

意図した契約変更の場合は差分を確認し、`cp "$contract" docs/openapi.json` で正本を更新して実装とともにレビューします。

## プロジェクト文書

- [システム仕様書](docs/specification.md)
- [開発計画](docs/development-plan.md)
- [貢献規約](CONTRIBUTING.md)
- [AI 開発方針](docs/ai-development-policy.md)
- [テスト戦略](docs/test-strategy.md)
- [アーキテクチャ](docs/architecture.md)
- [設計判断記録（ADR）](docs/adr/README.md)
- [M1-03 のレビューと未検証事項](docs/m1-03-review-response.md#未検証事項の引き継ぎ)

## ライセンス

プロジェクト本体には [MIT License](LICENSE) が適用されます。第三者の依存ライブラリとテンプレートの表示は[第三者ライセンスの確認記録](docs/third-party-licenses.md)を参照してください。

## 品質検査

上記の固定ツールとロックファイルで依存を導入してから、[M1-04 で整備した品質管理・自動テスト・CI 基盤](docs/m1-04-review-response.md#第2回独立レビューと最終承認)の共通コマンドを実行します。API の行カバレッジは単体テストと隔離した PostgreSQL での統合テストを合わせて計測します。

DB 試験には Docker Compose、Bash、`python3`、`setsid` が必要です。E2E は下記の手順で取得する Chromium を起動できる Linux 環境で実行してください。

```sh
npm --prefix apps/web run check
npm --prefix apps/web run test:coverage
(cd apps/api && uv run --locked ruff check . && uv run --locked ruff format --check .)
(cd apps/api && uv run --locked mypy app migrations scripts tests)
./scripts/test-db.sh coverage
./scripts/check-contract.sh
./scripts/test-db.sh integration
apps/web/node_modules/.bin/playwright install chromium
./scripts/test-db.sh e2e
./scripts/check-dependencies.sh
./scripts/check-secrets.sh
```

Docker 検証スクリプトは隔離プロジェクトを作成し、終了時に回収します。準備確認の障害試験は `./scripts/test-db.sh fault` で実行します。[テスト戦略](docs/test-strategy.md)、[M1-04 検証記録](docs/m1-04-verification.md)、[M1-05 検証記録](docs/m1-05-verification.md)を参照してください。

## M1-06 の追加検証と開発の優先順位

[M1-06 の認可基盤](https://github.com/AkiraMiyakoda/asset-registry/pull/9)では、通常の回帰試験と[必須 CI 7 項目](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52148617511)がすべて成功しました。AI 開発支援ツールの安全上の制約により、追加の失敗注入試験 5 種類は実施していません。これらの条件でセッション期限切れのテストが異常を検出できるかは未検証です。

プロジェクト管理者は、品質基準と必須 CI を維持し、ポートフォリオ全体の完成を優先すると判断しました。[M1-06 の最終承認](docs/m1-06-verification.md#人間による最終承認)で受容した未検証範囲は M1-07 にも引き継いでいます。

## M1-07 の検証範囲

セッション作成から有効期限までの差が12時間で、本人情報の参照後も延長されないことを確認しました。12時間の実時間経過と、作成時刻がログイン直前・直後の DB 時刻の範囲に収まるかは未検証です。後者は [M107-01（Low）](docs/reviews/m1-07-summary.md) として管理者が受容しました（Accepted）。試験の改善は未実施です。
