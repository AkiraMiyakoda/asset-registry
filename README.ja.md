# Asset Registry

[English](README.md)

Asset Registry は、架空の小規模企業で備品の管理と貸出・返却を行う Web アプリケーションと REST API を題材にしたポートフォリオです。要求分析、設計、テスト、レビュー、リリース、運用を通じて、AI を活用したソフトウェア開発の進め方を示します。最終判断は人間の管理者が担います。

現在は **M1-02（プロジェクト初期化）** です。Web 画面で API の接続状態を表示します。DB 接続、認証、資産・貸出管理、CI、公開デモは後続のマイルストーンで扱います。

Web は TypeScript・React・Vite、API は Python・FastAPI を使用します。採択済みの設計では、データベースに PostgreSQL、開発環境全体の構成に Docker Compose を使用します。

## ローカル開発

Node.js **24.24.0**、npm **11.21.3**、CPython **3.14.11**、uv **0.13.9** を使用します。Node.js は `.node-version`、Python は `apps/api/.python-version` で固定しています。

`.node-version` は必要なバージョンを示すファイルです。`npm ci` の前に、使用する端末でバージョン管理ツールから Node.js 24.24.0 を選ぶか、展開した Node.js 24.24.0 の `bin` を PATH の先頭に追加します。パスは実際の展開先に置き換えてください。

```sh
export PATH="/path/to/node-v24.24.0/bin:$PATH"
node --version  # v24.24.0
npm --version   # 11.21.3
```

`EBADENGINE` が出た場合は、エラーの `Actual` と上のバージョンを照合します。Web を別の端末で起動する場合は、その端末でも同じバージョンを選択します。

### Python の導入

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
(cd apps/api && uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000)
```

```sh
npm --prefix apps/web run dev
```

[Web 画面](http://127.0.0.1:5173/)を開くと、接続中の表示に続いて API の接続結果が表示されます。API を停止して画面を再読み込みすると通信失敗を確認できます。ブラウザからの同一オリジンの `/healthz` リクエストは Vite が API に転送します。

```sh
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/openapi.json
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

ヘルスチェックの応答は `{"status":"ok"}` です。型検査とビルドをまとめて実行するには `npm --prefix apps/web run check` を使います。成果物の出力先は `apps/web/dist/` です。Vite の開発サーバー以外で配信する場合は、同一オリジンの `/healthz` を API に転送します。

API 起動時は OpenAPI JSON を取得できます。無効にするには、API プロセスの環境変数に `ASSET_REGISTRY_OPENAPI_ENABLED=false` を設定します。設定は[環境変数の例](apps/api/.env.example)を参照してください。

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
