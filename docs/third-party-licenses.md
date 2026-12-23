# 第三者ライセンスの確認記録

2026-12-23 に `apps/web/package-lock.json` と `apps/api/uv.lock` に固定された外部パッケージのバージョンを公式レジストリと照合した。npm は現在の環境にインストールされない27件を含む52件、PyPI は21件。以下は各公開版のライセンス表示。配布形態が変わる場合は、対象アーティファクトに含まれるライセンス文・NOTICE と配布条件も確認する。

リポジトリのソースには依存パッケージ、ビルド成果物、コンテナイメージは同梱していない。Dockerfile は外部イメージを参照する。公開ソースに含まれる Alembic テンプレートの表示は下記のとおり。画像・フォント等の外部素材ファイルは追跡対象に見つからなかった。由来に関する確認は作業ツリーとローカル履歴で確認できる範囲に限る。

## Alembic 移行テンプレート

`apps/api/migrations/script.py.mako` は、固定バージョン Alembic 1.20.1 の `alembic/templates/generic/script.py.mako` に由来する構造を含む。同バージョンの配布物に含まれる著作権表示と許諾文を以下に保持する。

```text
Copyright 2009-2026 Michael Bayer.

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## npm

| パッケージ | バージョン | ライセンス表示 |
| --- | --- | --- |
| [@oxc-project/types](https://registry.npmjs.org/%40oxc-project%2Ftypes/0.163.0) | 0.163.0 | MIT |
| [@rolldown/binding-android-arm-eabi](https://registry.npmjs.org/%40rolldown%2Fbinding-android-arm-eabi/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-android-arm64](https://registry.npmjs.org/%40rolldown%2Fbinding-android-arm64/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-darwin-arm64](https://registry.npmjs.org/%40rolldown%2Fbinding-darwin-arm64/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-darwin-x64](https://registry.npmjs.org/%40rolldown%2Fbinding-darwin-x64/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-freebsd-x64](https://registry.npmjs.org/%40rolldown%2Fbinding-freebsd-x64/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-arm-gnueabihf](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-arm-gnueabihf/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-arm64-gnu](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-arm64-gnu/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-arm64-musl](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-arm64-musl/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-ppc64-gnu](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-ppc64-gnu/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-s390x-gnu](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-s390x-gnu/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-x64-gnu](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-x64-gnu/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-linux-x64-musl](https://registry.npmjs.org/%40rolldown%2Fbinding-linux-x64-musl/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-openharmony-arm64](https://registry.npmjs.org/%40rolldown%2Fbinding-openharmony-arm64/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-wasm32-wasi](https://registry.npmjs.org/%40rolldown%2Fbinding-wasm32-wasi/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-win32-arm64-msvc](https://registry.npmjs.org/%40rolldown%2Fbinding-win32-arm64-msvc/1.5.1) | 1.5.1 | MIT |
| [@rolldown/binding-win32-x64-msvc](https://registry.npmjs.org/%40rolldown%2Fbinding-win32-x64-msvc/1.5.1) | 1.5.1 | MIT |
| [@rolldown/pluginutils](https://registry.npmjs.org/%40rolldown%2Fpluginutils/1.1.2) | 1.1.2 | MIT |
| [@types/node](https://registry.npmjs.org/%40types%2Fnode/24.19.5) | 24.19.5 | MIT |
| [@types/react](https://registry.npmjs.org/%40types%2Freact/19.3.4) | 19.3.4 | MIT |
| [@types/react-dom](https://registry.npmjs.org/%40types%2Freact-dom/19.3.0) | 19.3.0 | MIT |
| [@vitejs/plugin-react](https://registry.npmjs.org/%40vitejs%2Fplugin-react/6.4.0) | 6.4.0 | MIT |
| [csstype](https://registry.npmjs.org/csstype/3.2.4) | 3.2.4 | MIT |
| [detect-libc](https://registry.npmjs.org/detect-libc/2.1.2) | 2.1.2 | Apache-2.0 |
| [fdir](https://registry.npmjs.org/fdir/6.5.0) | 6.5.0 | MIT |
| [fsevents](https://registry.npmjs.org/fsevents/2.3.3) | 2.3.3 | MIT |
| [lightningcss](https://registry.npmjs.org/lightningcss/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-android-arm64](https://registry.npmjs.org/lightningcss-android-arm64/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-darwin-arm64](https://registry.npmjs.org/lightningcss-darwin-arm64/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-darwin-x64](https://registry.npmjs.org/lightningcss-darwin-x64/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-freebsd-x64](https://registry.npmjs.org/lightningcss-freebsd-x64/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-linux-arm-gnueabihf](https://registry.npmjs.org/lightningcss-linux-arm-gnueabihf/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-linux-arm64-gnu](https://registry.npmjs.org/lightningcss-linux-arm64-gnu/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-linux-arm64-musl](https://registry.npmjs.org/lightningcss-linux-arm64-musl/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-linux-x64-gnu](https://registry.npmjs.org/lightningcss-linux-x64-gnu/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-linux-x64-musl](https://registry.npmjs.org/lightningcss-linux-x64-musl/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-win32-arm64-msvc](https://registry.npmjs.org/lightningcss-win32-arm64-msvc/1.33.0) | 1.33.0 | MPL-2.0 |
| [lightningcss-win32-x64-msvc](https://registry.npmjs.org/lightningcss-win32-x64-msvc/1.33.0) | 1.33.0 | MPL-2.0 |
| [nanoid](https://registry.npmjs.org/nanoid/3.3.20) | 3.3.20 | MIT |
| [napi-windows-process-start-time](https://registry.npmjs.org/napi-windows-process-start-time/0.1.0) | 0.1.0 | MIT |
| [picocolors](https://registry.npmjs.org/picocolors/1.1.1) | 1.1.1 | ISC |
| [picomatch](https://registry.npmjs.org/picomatch/4.0.7) | 4.0.7 | MIT |
| [postcss](https://registry.npmjs.org/postcss/8.5.35) | 8.5.35 | MIT |
| [react](https://registry.npmjs.org/react/19.3.1) | 19.3.1 | MIT |
| [react-dom](https://registry.npmjs.org/react-dom/19.3.1) | 19.3.1 | MIT |
| [rolldown](https://registry.npmjs.org/rolldown/1.5.1) | 1.5.1 | MIT |
| [scheduler](https://registry.npmjs.org/scheduler/0.28.0) | 0.28.0 | MIT |
| [source-map-js](https://registry.npmjs.org/source-map-js/1.3.0) | 1.3.0 | BSD-3-Clause |
| [tinyglobby](https://registry.npmjs.org/tinyglobby/0.2.17) | 0.2.17 | MIT |
| [typescript](https://registry.npmjs.org/typescript/5.9.3) | 5.9.3 | Apache-2.0 |
| [undici-types](https://registry.npmjs.org/undici-types/7.24.6) | 7.24.6 | MIT |
| [vite](https://registry.npmjs.org/vite/8.4.5) | 8.4.5 | MIT |

## PyPI

| パッケージ | バージョン | ライセンス表示 |
| --- | --- | --- |
| [alembic](https://pypi.org/pypi/alembic/1.20.1/json) | 1.20.1 | MIT |
| [annotated-doc](https://pypi.org/pypi/annotated-doc/0.0.7/json) | 0.0.7 | MIT |
| [annotated-types](https://pypi.org/pypi/annotated-types/0.8.0/json) | 0.8.0 | MIT |
| [anyio](https://pypi.org/pypi/anyio/4.16.0/json) | 4.16.0 | MIT |
| [click](https://pypi.org/pypi/click/8.5.1/json) | 8.5.1 | BSD-3-Clause |
| [fastapi](https://pypi.org/pypi/fastapi/0.168.4/json) | 0.168.4 | MIT |
| [h11](https://pypi.org/pypi/h11/0.16.0/json) | 0.16.0 | MIT License |
| [idna](https://pypi.org/pypi/idna/3.22/json) | 3.22 | BSD-3-Clause |
| [mako](https://pypi.org/pypi/mako/1.4.3/json) | 1.4.3 | MIT |
| [markupsafe](https://pypi.org/pypi/markupsafe/3.0.4/json) | 3.0.4 | BSD-3-Clause |
| [opentelemetry-api](https://pypi.org/pypi/opentelemetry-api/1.46.2/json) | 1.46.2 | Apache-2.0 |
| [psycopg](https://pypi.org/pypi/psycopg/3.3.10/json) | 3.3.10 | LGPL-3.0-only |
| [psycopg-binary](https://pypi.org/pypi/psycopg-binary/3.3.10/json) | 3.3.10 | LGPL-3.0-only |
| [pydantic](https://pypi.org/pypi/pydantic/2.14.4/json) | 2.14.4 | MIT |
| [pydantic-core](https://pypi.org/pypi/pydantic-core/2.50.5/json) | 2.50.5 | MIT |
| [sqlalchemy](https://pypi.org/pypi/sqlalchemy/2.1.10/json) | 2.1.10 | MIT |
| [starlette](https://pypi.org/pypi/starlette/1.11.2/json) | 1.11.2 | BSD-3-Clause |
| [typing-extensions](https://pypi.org/pypi/typing-extensions/4.16.0/json) | 4.16.0 | PSF-2.0 |
| [typing-inspection](https://pypi.org/pypi/typing-inspection/0.4.5/json) | 0.4.5 | MIT |
| [tzdata](https://pypi.org/pypi/tzdata/2026.6/json) | 2026.6 | Apache-2.0 |
| [uvicorn](https://pypi.org/pypi/uvicorn/0.58.0/json) | 0.58.0 | BSD-3-Clause |
