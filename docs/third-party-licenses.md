# 第三者ライセンスの確認記録

2026-12-23 に `apps/web/package-lock.json` と `apps/api/uv.lock` に固定された外部パッケージのバージョンを公式レジストリと照合した。npm は現在の環境にインストールされない27件を含む52件、PyPI は21件。2026-12-24 の M1-04 で開発・検査用依存を追加した。以下は更新後の固定版のライセンス表示。配布形態が変わる場合は、対象アーティファクトに含まれるライセンス文・NOTICE と配布条件も確認する。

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

固定版 248 件。

| パッケージ | バージョン | ライセンス表示 |
| --- | --- | --- |
| [@babel/code-frame](https://registry.npmjs.org/%40babel%2Fcode-frame/7.29.20) | 7.29.20 | MIT |
| [@babel/helper-string-parser](https://registry.npmjs.org/%40babel%2Fhelper-string-parser/7.29.20) | 7.29.20 | MIT |
| [@babel/helper-validator-identifier](https://registry.npmjs.org/%40babel%2Fhelper-validator-identifier/7.29.20) | 7.29.20 | MIT |
| [@babel/parser](https://registry.npmjs.org/%40babel%2Fparser/7.29.21) | 7.29.21 | MIT |
| [@babel/runtime](https://registry.npmjs.org/%40babel%2Fruntime/7.29.20) | 7.29.20 | MIT |
| [@babel/types](https://registry.npmjs.org/%40babel%2Ftypes/7.29.20) | 7.29.20 | MIT |
| [@bcoe/v8-coverage](https://registry.npmjs.org/%40bcoe%2Fv8-coverage/1.0.2) | 1.0.2 | MIT |
| [@cacheable/memory](https://registry.npmjs.org/%40cacheable%2Fmemory/2.2.2) | 2.2.2 | MIT |
| [@cacheable/utils](https://registry.npmjs.org/%40cacheable%2Futils/2.5.2) | 2.5.2 | MIT |
| [@eslint-community/eslint-utils](https://registry.npmjs.org/%40eslint-community%2Feslint-utils/4.10.1) | 4.10.1 | MIT |
| [@eslint-community/regexpp](https://registry.npmjs.org/%40eslint-community%2Fregexpp/4.12.4) | 4.12.4 | MIT |
| [@eslint/config-array](https://registry.npmjs.org/%40eslint%2Fconfig-array/0.23.7) | 0.23.7 | Apache-2.0 |
| [@eslint/config-helpers](https://registry.npmjs.org/%40eslint%2Fconfig-helpers/0.7.0) | 0.7.0 | Apache-2.0 |
| [@eslint/core](https://registry.npmjs.org/%40eslint%2Fcore/1.2.1) | 1.2.1 | Apache-2.0 |
| [@eslint/js](https://registry.npmjs.org/%40eslint%2Fjs/10.0.1) | 10.0.1 | MIT |
| [@eslint/object-schema](https://registry.npmjs.org/%40eslint%2Fobject-schema/3.0.5) | 3.0.5 | Apache-2.0 |
| [@eslint/plugin-kit](https://registry.npmjs.org/%40eslint%2Fplugin-kit/0.7.3) | 0.7.3 | Apache-2.0 |
| [@exodus/bytes](https://registry.npmjs.org/%40exodus%2Fbytes/1.16.0) | 1.16.0 | MIT |
| [@humanfs/core](https://registry.npmjs.org/%40humanfs%2Fcore/0.19.2) | 0.19.2 | Apache-2.0 |
| [@humanfs/node](https://registry.npmjs.org/%40humanfs%2Fnode/0.16.8) | 0.16.8 | Apache-2.0 |
| [@humanfs/types](https://registry.npmjs.org/%40humanfs%2Ftypes/0.15.0) | 0.15.0 | Apache-2.0 |
| [@humanwhocodes/module-importer](https://registry.npmjs.org/%40humanwhocodes%2Fmodule-importer/1.0.1) | 1.0.1 | Apache-2.0 |
| [@humanwhocodes/retry](https://registry.npmjs.org/%40humanwhocodes%2Fretry/0.4.3) | 0.4.3 | Apache-2.0 |
| [@isaacs/nonrecursive-glob-match](https://registry.npmjs.org/%40isaacs%2Fnonrecursive-glob-match/1.1.10) | 1.1.10 | BlueOak-1.0.0 |
| [@jridgewell/resolve-uri](https://registry.npmjs.org/%40jridgewell%2Fresolve-uri/3.1.3) | 3.1.3 | MIT |
| [@jridgewell/sourcemap-codec](https://registry.npmjs.org/%40jridgewell%2Fsourcemap-codec/1.6.0) | 1.6.0 | MIT |
| [@jridgewell/trace-mapping](https://registry.npmjs.org/%40jridgewell%2Ftrace-mapping/0.3.31) | 0.3.31 | MIT |
| [@keyv/bigmap](https://registry.npmjs.org/%40keyv%2Fbigmap/1.3.1) | 1.3.1 | MIT |
| [@keyv/serialize](https://registry.npmjs.org/%40keyv%2Fserialize/1.1.1) | 1.1.1 | MIT |
| [@oxc-project/types](https://registry.npmjs.org/%40oxc-project%2Ftypes/0.163.0) | 0.163.0 | MIT |
| [@playwright/test](https://registry.npmjs.org/%40playwright%2Ftest/1.66.1) | 1.66.1 | Apache-2.0 |
| [@redocly/ajv](https://registry.npmjs.org/%40redocly%2Fajv/8.11.2) | 8.11.2 | MIT |
| [@redocly/config](https://registry.npmjs.org/%40redocly%2Fconfig/0.22.0) | 0.22.0 | MIT |
| [@redocly/openapi-core](https://registry.npmjs.org/%40redocly%2Fopenapi-core/1.34.25) | 1.34.25 | MIT |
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
| [@testing-library/dom](https://registry.npmjs.org/%40testing-library%2Fdom/10.4.2) | 10.4.2 | MIT |
| [@testing-library/react](https://registry.npmjs.org/%40testing-library%2Freact/16.3.3) | 16.3.3 | MIT |
| [@types/aria-query](https://registry.npmjs.org/%40types%2Faria-query/5.0.4) | 5.0.4 | MIT |
| [@types/chai](https://registry.npmjs.org/%40types%2Fchai/5.2.3) | 5.2.3 | MIT |
| [@types/deep-eql](https://registry.npmjs.org/%40types%2Fdeep-eql/4.0.2) | 4.0.2 | MIT |
| [@types/estree](https://registry.npmjs.org/%40types%2Festree/1.0.11) | 1.0.11 | MIT |
| [@types/json-schema](https://registry.npmjs.org/%40types%2Fjson-schema/7.0.15) | 7.0.15 | MIT |
| [@types/node](https://registry.npmjs.org/%40types%2Fnode/24.19.5) | 24.19.5 | MIT |
| [@types/react](https://registry.npmjs.org/%40types%2Freact/19.3.4) | 19.3.4 | MIT |
| [@types/react-dom](https://registry.npmjs.org/%40types%2Freact-dom/19.3.0) | 19.3.0 | MIT |
| [@typescript-eslint/eslint-plugin](https://registry.npmjs.org/%40typescript-eslint%2Feslint-plugin/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/parser](https://registry.npmjs.org/%40typescript-eslint%2Fparser/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/project-service](https://registry.npmjs.org/%40typescript-eslint%2Fproject-service/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/scope-manager](https://registry.npmjs.org/%40typescript-eslint%2Fscope-manager/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/tsconfig-utils](https://registry.npmjs.org/%40typescript-eslint%2Ftsconfig-utils/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/type-utils](https://registry.npmjs.org/%40typescript-eslint%2Ftype-utils/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/types](https://registry.npmjs.org/%40typescript-eslint%2Ftypes/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/typescript-estree](https://registry.npmjs.org/%40typescript-eslint%2Ftypescript-estree/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/utils](https://registry.npmjs.org/%40typescript-eslint%2Futils/8.77.0) | 8.77.0 | MIT |
| [@typescript-eslint/visitor-keys](https://registry.npmjs.org/%40typescript-eslint%2Fvisitor-keys/8.77.0) | 8.77.0 | MIT |
| [@vitejs/plugin-react](https://registry.npmjs.org/%40vitejs%2Fplugin-react/6.4.0) | 6.4.0 | MIT |
| [@vitest/coverage-v8](https://registry.npmjs.org/%40vitest%2Fcoverage-v8/5.1.2) | 5.1.2 | MIT |
| [@vitest/istanbul-lib-coverage](https://registry.npmjs.org/%40vitest%2Fistanbul-lib-coverage/2.2.0) | 2.2.0 | MIT |
| [@vitest/istanbul-lib-report](https://registry.npmjs.org/%40vitest%2Fistanbul-lib-report/2.2.0) | 2.2.0 | MIT |
| [@vitest/mocker](https://registry.npmjs.org/%40vitest%2Fmocker/5.1.2) | 5.1.2 | MIT |
| [@vitest/spy](https://registry.npmjs.org/%40vitest%2Fspy/5.1.2) | 5.1.2 | MIT |
| [acorn](https://registry.npmjs.org/acorn/8.19.2) | 8.19.2 | MIT |
| [acorn-jsx](https://registry.npmjs.org/acorn-jsx/5.3.2) | 5.3.2 | MIT |
| [agent-base](https://registry.npmjs.org/agent-base/7.1.4) | 7.1.4 | MIT |
| [ajv](https://registry.npmjs.org/ajv/6.15.0) | 6.15.0 | MIT |
| [ansi-colors](https://registry.npmjs.org/ansi-colors/4.1.3) | 4.1.3 | MIT |
| [ansi-regex](https://registry.npmjs.org/ansi-regex/5.0.1) | 5.0.1 | MIT |
| [ansi-styles](https://registry.npmjs.org/ansi-styles/5.2.0) | 5.2.0 | MIT |
| [argparse](https://registry.npmjs.org/argparse/2.0.1) | 2.0.1 | Python-2.0 |
| [aria-query](https://registry.npmjs.org/aria-query/5.3.0) | 5.3.0 | Apache-2.0 |
| [assertion-error](https://registry.npmjs.org/assertion-error/2.0.1) | 2.0.1 | MIT |
| [ast-v8-to-istanbul](https://registry.npmjs.org/ast-v8-to-istanbul/1.1.1) | 1.1.1 | MIT |
| [balanced-match](https://registry.npmjs.org/balanced-match/1.0.2) | 1.0.2 | MIT |
| [balanced-match](https://registry.npmjs.org/balanced-match/4.0.4) | 4.0.4 | MIT |
| [bcp-47](https://registry.npmjs.org/bcp-47/3.0.1) | 3.0.1 | MIT |
| [bcp-47-match](https://registry.npmjs.org/bcp-47-match/3.0.0) | 3.0.0 | MIT |
| [brace-expansion](https://registry.npmjs.org/brace-expansion/2.1.8) | 2.1.8 | MIT |
| [brace-expansion](https://registry.npmjs.org/brace-expansion/5.1.6) | 5.1.6 | MIT |
| [cacheable](https://registry.npmjs.org/cacheable/2.6.0) | 2.6.0 | MIT |
| [chai](https://registry.npmjs.org/chai/6.3.0) | 6.3.0 | MIT |
| [change-case](https://registry.npmjs.org/change-case/5.4.4) | 5.4.4 | MIT |
| [character-entities](https://registry.npmjs.org/character-entities/2.0.2) | 2.0.2 | MIT |
| [colorette](https://registry.npmjs.org/colorette/1.4.0) | 1.4.0 | MIT |
| [cross-spawn](https://registry.npmjs.org/cross-spawn/7.1.2) | 7.1.2 | MIT |
| [csstype](https://registry.npmjs.org/csstype/3.2.4) | 3.2.4 | MIT |
| [data-urls](https://registry.npmjs.org/data-urls/8.0.0) | 8.0.0 | MIT |
| [debug](https://registry.npmjs.org/debug/4.4.3) | 4.4.3 | MIT |
| [decimal.js](https://registry.npmjs.org/decimal.js/10.6.0) | 10.6.0 | MIT |
| [deep-is](https://registry.npmjs.org/deep-is/0.1.4) | 0.1.4 | MIT |
| [dequal](https://registry.npmjs.org/dequal/2.0.3) | 2.0.3 | MIT |
| [detect-libc](https://registry.npmjs.org/detect-libc/2.1.2) | 2.1.2 | Apache-2.0 |
| [dom-accessibility-api](https://registry.npmjs.org/dom-accessibility-api/0.5.16) | 0.5.16 | MIT |
| [entities](https://registry.npmjs.org/entities/9.0.0) | 9.0.0 | BSD-2-Clause |
| [es-module-lexer](https://registry.npmjs.org/es-module-lexer/2.3.2) | 2.3.2 | MIT |
| [escape-string-regexp](https://registry.npmjs.org/escape-string-regexp/4.0.0) | 4.0.0 | MIT |
| [eslint](https://registry.npmjs.org/eslint/10.17.0) | 10.17.0 | MIT |
| [eslint-scope](https://registry.npmjs.org/eslint-scope/9.1.3) | 9.1.3 | BSD-2-Clause |
| [eslint-visitor-keys](https://registry.npmjs.org/eslint-visitor-keys/3.4.3) | 3.4.3 | Apache-2.0 |
| [eslint-visitor-keys](https://registry.npmjs.org/eslint-visitor-keys/5.0.1) | 5.0.1 | Apache-2.0 |
| [espree](https://registry.npmjs.org/espree/11.2.0) | 11.2.0 | BSD-2-Clause |
| [esquery](https://registry.npmjs.org/esquery/1.7.0) | 1.7.0 | BSD-3-Clause |
| [estraverse](https://registry.npmjs.org/estraverse/5.3.0) | 5.3.0 | BSD-2-Clause |
| [estree-walker](https://registry.npmjs.org/estree-walker/3.0.3) | 3.0.3 | MIT |
| [esutils](https://registry.npmjs.org/esutils/2.0.3) | 2.0.3 | BSD-2-Clause |
| [expect-type](https://registry.npmjs.org/expect-type/1.4.0) | 1.4.0 | Apache-2.0 |
| [fast-deep-equal](https://registry.npmjs.org/fast-deep-equal/3.1.3) | 3.1.3 | MIT |
| [fast-json-stable-stringify](https://registry.npmjs.org/fast-json-stable-stringify/2.1.0) | 2.1.0 | MIT |
| [fast-levenshtein](https://registry.npmjs.org/fast-levenshtein/2.0.6) | 2.0.6 | MIT |
| [fdir](https://registry.npmjs.org/fdir/6.5.0) | 6.5.0 | MIT |
| [file-entry-cache](https://registry.npmjs.org/file-entry-cache/11.1.7) | 11.1.7 | MIT |
| [find-up](https://registry.npmjs.org/find-up/5.0.0) | 5.0.0 | MIT |
| [flat-cache](https://registry.npmjs.org/flat-cache/6.1.25) | 6.1.25 | MIT |
| [flatted](https://registry.npmjs.org/flatted/3.6.1) | 3.6.1 | ISC |
| [fsevents](https://registry.npmjs.org/fsevents/2.3.3) | 2.3.3 | MIT |
| [glob-parent](https://registry.npmjs.org/glob-parent/6.0.2) | 6.0.2 | ISC |
| [hashery](https://registry.npmjs.org/hashery/1.5.1) | 1.5.1 | MIT |
| [hashery](https://registry.npmjs.org/hashery/3.0.6) | 3.0.6 | MIT |
| [hookified](https://registry.npmjs.org/hookified/1.15.1) | 1.15.1 | MIT |
| [hookified](https://registry.npmjs.org/hookified/3.3.1) | 3.3.1 | MIT |
| [html-encoding-sniffer](https://registry.npmjs.org/html-encoding-sniffer/7.0.0) | 7.0.0 | MIT |
| [https-proxy-agent](https://registry.npmjs.org/https-proxy-agent/7.0.6) | 7.0.6 | MIT |
| [ignore](https://registry.npmjs.org/ignore/5.3.2) | 5.3.2 | MIT |
| [ignore](https://registry.npmjs.org/ignore/7.0.18) | 7.0.18 | MIT |
| [imurmurhash](https://registry.npmjs.org/imurmurhash/0.1.4) | 0.1.4 | MIT |
| [index-to-position](https://registry.npmjs.org/index-to-position/1.2.0) | 1.2.0 | MIT |
| [is-alphabetical](https://registry.npmjs.org/is-alphabetical/2.0.1) | 2.0.1 | MIT |
| [is-alphanumerical](https://registry.npmjs.org/is-alphanumerical/2.0.1) | 2.0.1 | MIT |
| [is-decimal](https://registry.npmjs.org/is-decimal/2.0.1) | 2.0.1 | MIT |
| [is-extglob](https://registry.npmjs.org/is-extglob/2.1.1) | 2.1.1 | MIT |
| [is-glob](https://registry.npmjs.org/is-glob/4.0.3) | 4.0.3 | MIT |
| [is-potential-custom-element-name](https://registry.npmjs.org/is-potential-custom-element-name/1.0.1) | 1.0.1 | MIT |
| [isexe](https://registry.npmjs.org/isexe/2.0.0) | 2.0.0 | ISC |
| [js-levenshtein](https://registry.npmjs.org/js-levenshtein/1.1.6) | 1.1.6 | MIT |
| [js-tokens](https://registry.npmjs.org/js-tokens/10.0.3) | 10.0.3 | MIT |
| [js-tokens](https://registry.npmjs.org/js-tokens/4.0.0) | 4.0.0 | MIT |
| [js-yaml](https://registry.npmjs.org/js-yaml/4.3.3) | 4.3.3 | MIT |
| [jsdom](https://registry.npmjs.org/jsdom/31.3.0) | 31.3.0 | MIT |
| [json-schema-traverse](https://registry.npmjs.org/json-schema-traverse/0.4.1) | 0.4.1 | MIT |
| [json-schema-traverse](https://registry.npmjs.org/json-schema-traverse/1.0.0) | 1.0.0 | MIT |
| [json-stable-stringify-without-jsonify](https://registry.npmjs.org/json-stable-stringify-without-jsonify/1.0.1) | 1.0.1 | MIT |
| [keyv](https://registry.npmjs.org/keyv/5.6.0) | 5.6.0 | MIT |
| [levn](https://registry.npmjs.org/levn/0.4.1) | 0.4.1 | MIT |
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
| [locate-path](https://registry.npmjs.org/locate-path/6.0.0) | 6.0.0 | MIT |
| [lru-cache](https://registry.npmjs.org/lru-cache/11.6.6) | 11.6.6 | BlueOak-1.0.0 |
| [lz-string](https://registry.npmjs.org/lz-string/1.5.0) | 1.5.0 | MIT |
| [magic-string](https://registry.npmjs.org/magic-string/1.5.3) | 1.5.3 | MIT |
| [magicast](https://registry.npmjs.org/magicast/0.5.5) | 0.5.5 | MIT |
| [minimatch](https://registry.npmjs.org/minimatch/11.0.22) | 11.0.22 | BlueOak-1.0.0 |
| [minimatch](https://registry.npmjs.org/minimatch/5.1.9) | 5.1.9 | ISC |
| [ms](https://registry.npmjs.org/ms/2.1.3) | 2.1.3 | MIT |
| [nanoid](https://registry.npmjs.org/nanoid/3.3.20) | 3.3.20 | MIT |
| [napi-windows-process-start-time](https://registry.npmjs.org/napi-windows-process-start-time/0.1.0) | 0.1.0 | MIT |
| [natural-compare](https://registry.npmjs.org/natural-compare/1.4.0) | 1.4.0 | MIT |
| [obug](https://registry.npmjs.org/obug/3.0.0) | 3.0.0 | MIT |
| [openapi-fetch](https://registry.npmjs.org/openapi-fetch/0.17.0) | 0.17.0 | MIT |
| [openapi-typescript](https://registry.npmjs.org/openapi-typescript/7.13.0) | 7.13.0 | MIT |
| [openapi-typescript-helpers](https://registry.npmjs.org/openapi-typescript-helpers/0.1.0) | 0.1.0 | MIT |
| [optionator](https://registry.npmjs.org/optionator/0.9.4) | 0.9.4 | MIT |
| [p-limit](https://registry.npmjs.org/p-limit/3.1.0) | 3.1.0 | MIT |
| [p-locate](https://registry.npmjs.org/p-locate/5.0.0) | 5.0.0 | MIT |
| [parse-json](https://registry.npmjs.org/parse-json/8.3.0) | 8.3.0 | MIT |
| [parse5](https://registry.npmjs.org/parse5/8.1.1) | 8.1.1 | MIT |
| [parse5-parser-stream](https://registry.npmjs.org/parse5-parser-stream/8.1.1) | 8.1.1 | MIT |
| [path-exists](https://registry.npmjs.org/path-exists/4.0.0) | 4.0.0 | MIT |
| [path-key](https://registry.npmjs.org/path-key/3.1.1) | 3.1.1 | MIT |
| [picocolors](https://registry.npmjs.org/picocolors/1.1.1) | 1.1.1 | ISC |
| [picomatch](https://registry.npmjs.org/picomatch/4.0.7) | 4.0.7 | MIT |
| [playwright](https://registry.npmjs.org/playwright/1.66.1) | 1.66.1 | Apache-2.0 |
| [playwright-core](https://registry.npmjs.org/playwright-core/1.66.1) | 1.66.1 | Apache-2.0 |
| [pluralize](https://registry.npmjs.org/pluralize/8.0.0) | 8.0.0 | MIT |
| [postcss](https://registry.npmjs.org/postcss/8.5.35) | 8.5.35 | MIT |
| [prelude-ls](https://registry.npmjs.org/prelude-ls/1.2.1) | 1.2.1 | MIT |
| [prettier](https://registry.npmjs.org/prettier/3.10.3) | 3.10.3 | MIT |
| [pretty-format](https://registry.npmjs.org/pretty-format/27.5.1) | 27.5.1 | MIT |
| [punycode](https://registry.npmjs.org/punycode/2.3.1) | 2.3.1 | MIT |
| [qified](https://registry.npmjs.org/qified/0.13.4) | 0.13.4 | MIT |
| [react](https://registry.npmjs.org/react/19.3.1) | 19.3.1 | MIT |
| [react-dom](https://registry.npmjs.org/react-dom/19.3.1) | 19.3.1 | MIT |
| [react-is](https://registry.npmjs.org/react-is/17.0.2) | 17.0.2 | MIT |
| [require-from-string](https://registry.npmjs.org/require-from-string/2.0.2) | 2.0.2 | MIT |
| [rolldown](https://registry.npmjs.org/rolldown/1.5.1) | 1.5.1 | MIT |
| [saxes](https://registry.npmjs.org/saxes/6.0.0) | 6.0.0 | ISC |
| [scheduler](https://registry.npmjs.org/scheduler/0.28.0) | 0.28.0 | MIT |
| [semver](https://registry.npmjs.org/semver/7.8.6) | 7.8.6 | ISC |
| [shebang-command](https://registry.npmjs.org/shebang-command/2.0.0) | 2.0.0 | MIT |
| [shebang-regex](https://registry.npmjs.org/shebang-regex/3.0.0) | 3.0.0 | MIT |
| [source-map-js](https://registry.npmjs.org/source-map-js/1.3.0) | 1.3.0 | BSD-3-Clause |
| [std-env](https://registry.npmjs.org/std-env/4.3.0) | 4.3.0 | MIT |
| [supports-color](https://registry.npmjs.org/supports-color/10.2.2) | 10.2.2 | MIT |
| [tinybench](https://registry.npmjs.org/tinybench/6.2.6) | 6.2.6 | MIT |
| [tinyexec](https://registry.npmjs.org/tinyexec/1.6.0) | 1.6.0 | MIT |
| [tinyglobby](https://registry.npmjs.org/tinyglobby/0.2.17) | 0.2.17 | MIT |
| [tinyrainbow](https://registry.npmjs.org/tinyrainbow/3.2.1) | 3.2.1 | MIT |
| [tldts](https://registry.npmjs.org/tldts/7.6.10) | 7.6.10 | MIT |
| [tldts-core](https://registry.npmjs.org/tldts-core/7.6.10) | 7.6.10 | MIT |
| [tough-cookie](https://registry.npmjs.org/tough-cookie/6.1.1) | 6.1.1 | BSD-3-Clause |
| [tr46](https://registry.npmjs.org/tr46/7.0.0) | 7.0.0 | MIT |
| [ts-api-utils](https://registry.npmjs.org/ts-api-utils/2.5.0) | 2.5.0 | MIT |
| [type-check](https://registry.npmjs.org/type-check/0.4.0) | 0.4.0 | MIT |
| [type-fest](https://registry.npmjs.org/type-fest/4.41.0) | 4.41.0 | (MIT OR CC0-1.0) |
| [typescript](https://registry.npmjs.org/typescript/5.9.3) | 5.9.3 | Apache-2.0 |
| [typescript-eslint](https://registry.npmjs.org/typescript-eslint/8.77.0) | 8.77.0 | MIT |
| [undici](https://registry.npmjs.org/undici/8.14.1) | 8.14.1 | MIT |
| [undici-types](https://registry.npmjs.org/undici-types/7.24.6) | 7.24.6 | MIT |
| [uri-js](https://registry.npmjs.org/uri-js/4.4.1) | 4.4.1 | BSD-2-Clause |
| [uri-js-replace](https://registry.npmjs.org/uri-js-replace/1.0.3) | 1.0.3 | MIT |
| [vite](https://registry.npmjs.org/vite/8.4.5) | 8.4.5 | MIT |
| [vitest](https://registry.npmjs.org/vitest/5.1.2) | 5.1.2 | MIT |
| [w3c-xmlserializer](https://registry.npmjs.org/w3c-xmlserializer/6.0.0) | 6.0.0 | MIT |
| [webidl-conversions](https://registry.npmjs.org/webidl-conversions/8.0.1) | 8.0.1 | BSD-2-Clause |
| [whatwg-mimetype](https://registry.npmjs.org/whatwg-mimetype/5.0.0) | 5.0.0 | MIT |
| [whatwg-url](https://registry.npmjs.org/whatwg-url/17.3.2) | 17.3.2 | MIT |
| [which](https://registry.npmjs.org/which/2.0.2) | 2.0.2 | ISC |
| [why-is-node-running](https://registry.npmjs.org/why-is-node-running/3.2.1) | 3.2.1 | MIT |
| [word-wrap](https://registry.npmjs.org/word-wrap/1.2.5) | 1.2.5 | MIT |
| [xml-name-validator](https://registry.npmjs.org/xml-name-validator/5.0.0) | 5.0.0 | Apache-2.0 |
| [xmlchars](https://registry.npmjs.org/xmlchars/2.2.0) | 2.2.0 | MIT |
| [yaml-ast-parser](https://registry.npmjs.org/yaml-ast-parser/0.0.43) | 0.0.43 | Apache-2.0 |
| [yargs-parser](https://registry.npmjs.org/yargs-parser/21.1.1) | 21.1.1 | ISC |
| [yocto-queue](https://registry.npmjs.org/yocto-queue/0.1.0) | 0.1.0 | MIT |

## PyPI

固定版 63 件。

| パッケージ | バージョン | ライセンス表示 |
| --- | --- | --- |
| [alembic](https://pypi.org/pypi/alembic/1.20.1/json) | 1.20.1 | MIT |
| [annotated-doc](https://pypi.org/pypi/annotated-doc/0.0.7/json) | 0.0.7 | MIT |
| [annotated-types](https://pypi.org/pypi/annotated-types/0.8.0/json) | 0.8.0 | MIT |
| [anyio](https://pypi.org/pypi/anyio/4.16.0/json) | 4.16.0 | MIT |
| [ast-serialize](https://pypi.org/pypi/ast-serialize/0.13.1/json) | 0.13.1 | MIT |
| [boolean-py](https://pypi.org/pypi/boolean-py/5.0/json) | 5.0 | BSD-2-Clause |
| [cachecontrol](https://pypi.org/pypi/cachecontrol/0.15.0/json) | 0.15.0 | Apache-2.0 |
| [certifi](https://pypi.org/pypi/certifi/2026.11.20/json) | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| [charset-normalizer](https://pypi.org/pypi/charset-normalizer/3.5.3/json) | 3.5.3 | MIT |
| [click](https://pypi.org/pypi/click/8.5.1/json) | 8.5.1 | BSD-3-Clause |
| [colorama](https://pypi.org/pypi/colorama/0.4.6/json) | 0.4.6 | BSD License |
| [coverage](https://pypi.org/pypi/coverage/7.18.0/json) | 7.18.0 | Apache-2.0 |
| [cyclonedx-python-lib](https://pypi.org/pypi/cyclonedx-python-lib/11.14.0/json) | 11.14.0 | Apache Software License |
| [defusedxml](https://pypi.org/pypi/defusedxml/0.7.1/json) | 0.7.1 | Python Software Foundation License |
| [fastapi](https://pypi.org/pypi/fastapi/0.168.4/json) | 0.168.4 | MIT |
| [filelock](https://pypi.org/pypi/filelock/4.7.0/json) | 4.7.0 | MIT |
| [h11](https://pypi.org/pypi/h11/0.16.0/json) | 0.16.0 | MIT License |
| [httpcore](https://pypi.org/pypi/httpcore/1.0.9/json) | 1.0.9 | BSD-3-Clause |
| [httpx](https://pypi.org/pypi/httpx/0.28.1/json) | 0.28.1 | BSD License |
| [idna](https://pypi.org/pypi/idna/3.22/json) | 3.22 | BSD-3-Clause |
| [iniconfig](https://pypi.org/pypi/iniconfig/2.3.1/json) | 2.3.1 | MIT |
| [librt](https://pypi.org/pypi/librt/0.17.0/json) | 0.17.0 | MIT |
| [license-expression](https://pypi.org/pypi/license-expression/30.4.4/json) | 30.4.4 | Apache-2.0 |
| [mako](https://pypi.org/pypi/mako/1.4.3/json) | 1.4.3 | MIT |
| [markdown-it-py](https://pypi.org/pypi/markdown-it-py/4.4.0/json) | 4.4.0 | MIT License |
| [markupsafe](https://pypi.org/pypi/markupsafe/3.0.4/json) | 3.0.4 | BSD-3-Clause |
| [mdurl](https://pypi.org/pypi/mdurl/0.1.2/json) | 0.1.2 | MIT License |
| [msgpack](https://pypi.org/pypi/msgpack/1.2.4/json) | 1.2.4 | Apache-2.0 |
| [mypy](https://pypi.org/pypi/mypy/2.5.0/json) | 2.5.0 | MIT |
| [mypy-extensions](https://pypi.org/pypi/mypy-extensions/1.2.0/json) | 1.2.0 | MIT |
| [opentelemetry-api](https://pypi.org/pypi/opentelemetry-api/1.46.2/json) | 1.46.2 | Apache-2.0 |
| [packageurl-python](https://pypi.org/pypi/packageurl-python/0.17.6/json) | 0.17.6 | MIT License |
| [packaging](https://pypi.org/pypi/packaging/26.4/json) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [pathspec](https://pypi.org/pypi/pathspec/1.1.1/json) | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| [pip](https://pypi.org/pypi/pip/26.3.1/json) | 26.3.1 | MIT |
| [pip-api](https://pypi.org/pypi/pip-api/0.0.35/json) | 0.0.35 | Apache Software License |
| [pip-audit](https://pypi.org/pypi/pip-audit/2.10.1/json) | 2.10.1 | Apache Software License |
| [pip-requirements-parser](https://pypi.org/pypi/pip-requirements-parser/32.0.1/json) | 32.0.1 | MIT |
| [platformdirs](https://pypi.org/pypi/platformdirs/4.16.0/json) | 4.16.0 | MIT |
| [pluggy](https://pypi.org/pypi/pluggy/1.7.0/json) | 1.7.0 | MIT License |
| [psycopg](https://pypi.org/pypi/psycopg/3.3.10/json) | 3.3.10 | LGPL-3.0-only |
| [psycopg-binary](https://pypi.org/pypi/psycopg-binary/3.3.10/json) | 3.3.10 | LGPL-3.0-only |
| [py-serializable](https://pypi.org/pypi/py-serializable/2.2.0/json) | 2.2.0 | Apache Software License |
| [pydantic](https://pypi.org/pypi/pydantic/2.14.4/json) | 2.14.4 | MIT |
| [pydantic-core](https://pypi.org/pypi/pydantic-core/2.50.5/json) | 2.50.5 | MIT |
| [pygments](https://pypi.org/pypi/pygments/2.21.1/json) | 2.21.1 | BSD-2-Clause |
| [pyparsing](https://pypi.org/pypi/pyparsing/3.3.4/json) | 3.3.4 | MIT |
| [pytest](https://pypi.org/pypi/pytest/9.2.0/json) | 9.2.0 | MIT |
| [pytest-asyncio](https://pypi.org/pypi/pytest-asyncio/1.5.0/json) | 1.5.0 | Apache-2.0 |
| [pytest-cov](https://pypi.org/pypi/pytest-cov/7.1.0/json) | 7.1.0 | MIT |
| [requests](https://pypi.org/pypi/requests/2.34.2/json) | 2.34.2 | Apache Software License |
| [rich](https://pypi.org/pypi/rich/15.0.0/json) | 15.0.0 | MIT License |
| [ruff](https://pypi.org/pypi/ruff/0.17.8/json) | 0.17.8 | MIT |
| [sortedcontainers](https://pypi.org/pypi/sortedcontainers/2.4.0/json) | 2.4.0 | Apache Software License |
| [sqlalchemy](https://pypi.org/pypi/sqlalchemy/2.1.10/json) | 2.1.10 | MIT |
| [starlette](https://pypi.org/pypi/starlette/1.11.2/json) | 1.11.2 | BSD-3-Clause |
| [tomli](https://pypi.org/pypi/tomli/2.5.0/json) | 2.5.0 | MIT |
| [tomli-w](https://pypi.org/pypi/tomli-w/1.2.0/json) | 1.2.0 | MIT License |
| [typing-extensions](https://pypi.org/pypi/typing-extensions/4.16.0/json) | 4.16.0 | PSF-2.0 |
| [typing-inspection](https://pypi.org/pypi/typing-inspection/0.4.5/json) | 0.4.5 | MIT |
| [tzdata](https://pypi.org/pypi/tzdata/2026.6/json) | 2026.6 | Apache-2.0 |
| [urllib3](https://pypi.org/pypi/urllib3/2.8.1/json) | 2.8.1 | MIT |
| [uvicorn](https://pypi.org/pypi/uvicorn/0.58.0/json) | 0.58.0 | BSD-3-Clause |

## CI ツール

- GitHub Actions の checkout、setup-node、setup-uv、upload-artifact と [Gitleaks](https://github.com/gitleaks/gitleaks/blob/v8.30.1/LICENSE) は MIT。
- Playwright の実行時に対応する Chromium 配布物を取得する。ブラウザの実行ファイルはリポジトリに含めない。

## M1-05 の PyPI 追加依存

| パッケージ | 解決版 | ライセンス表示 |
| --- | --- | --- |
| [argon2-cffi](https://pypi.org/project/argon2-cffi/25.1.0/) | 25.1.0 | MIT |
| [argon2-cffi-bindings](https://pypi.org/project/argon2-cffi-bindings/26.2.0/) | 26.2.0 | MIT |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [dnspython](https://pypi.org/project/dnspython/2.9.2/) | 2.9.2 | ISC |
| [email-validator](https://pypi.org/project/email-validator/2.4.0/) | 2.4.0 | Unlicense |
| [pwdlib](https://pypi.org/project/pwdlib/0.4.2/) | 0.4.2 | MIT |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |
