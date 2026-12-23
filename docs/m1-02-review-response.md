# M1-02 独立レビュー対応記録

初回指摘は本会話の「M1-02 独立レビュー結果」を参照する。以下は指摘への追記。関連する要求は [仕様書 v0.1.0](specification.md) の API・ヘルスチェック（第7節）、開発再現性（NFR-008）、保守性（NFR-009）。技術判断は [ADR-0002](adr/0002-frontend-stack.md)、[ADR-0005](adr/0005-package-management.md)、[ADR-0006](adr/0006-api-contract.md) を参照する。

## 第1回独立レビュー

初回レビューでは High 1件（ブラウザ互換性）、Medium 2件（Python の新規導入、OpenAPI 契約の正本）、Low 1件（アーキテクチャ文書の作業範囲）を記録した。Critical の指摘はなかった。通常の Chrome で正常応答と API 停止時の表示を確認し、`AbortSignal.any()` を無効化した Chrome で画面が空白になることを再現した。ブラウザ互換性の修正と再検証までマージと M1-03 移行を保留する判断だった。

## 修正対応

## High — ブラウザ互換性

- **指摘と原因** — `AbortSignal.any()` がないブラウザで、Effect が通信を開始する前に例外となり画面全体が空白になる。
- **対応** — [main.tsx](../apps/web/src/main.tsx) で単一の AbortController と5秒のタイマーを使用する。完了・失敗でタイマーを解除し、Effect のクリーンアップでは更新を無効にしたうえでタイマーと通信を止める。タイムアウトによる中断は通信失敗として扱う。
- **検証結果** — Linux x86_64 のヘッドレス Chrome を通常状態で起動し、同一オリジンでの正常応答と API 停止後の表示を確認した。別のテストでは Chrome 上で `AbortSignal.any` と `AbortSignal.timeout` を無効化し、成功、接続中、5秒タイムアウト、API 停止を確認した。クローンにだけアンマウント用フックを追加して待機中に解除し、通信の中断とタイマーの取消を確認した。StrictMode の初回 Effect の中断と再実行時のタイマー保持、成功・HTTP 失敗時のタイマー解除も確認した。
- **残存する制約** — Safari／iOS や対象下限のブラウザ実機は未検証。API 無効化テストは互換性の原因を再現したものであり、実機検証とは区別する。

## Medium — CPython の新規導入

- **指摘と原因** — uv 0.13.9 の当該 Linux 用配布カタログから 3.14.11 を取得できず、空の管理ディレクトリで `uv python install 3.14.11` が `No download found` になる。
- **対応** — [日本語 README](../README.md) と [英語 README](../README.en.md) に、[Astral の配布アーカイブ](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)からの導入と、実行ファイル・仮想環境それぞれのバージョン確認を記載した。
- **検証結果** — 新規一時ディレクトリに `curl -fsSL` で取得し、`sha256sum -c` と `tar -xzf` を実行した。展開した実行ファイルと、`uv sync --locked` 後の `uv run --locked python --version` はともに 3.14.11 を表示した。
- **残存する制約** — 代替手順は Linux x86_64（glibc）で検証した。他の OS・CPU の配布物は未検証。固定バージョンの変更はない。

## Medium — OpenAPI 契約の正本

- **指摘と原因** — ADR-0006 の正本が作成されておらず、実行時の JSON から契約差分を追跡できない。
- **対応** — 実装済みの `/healthz` のみを含む [openapi.json](openapi.json) を保存した。英日 README に、キーをソートした再生成、比較、更新の手順を追記した。
- **検証結果** — README の生成コマンドで2回出力し、`diff -u` で正本および相互との差分がないことを確認した。片方は OpenAPI HTTP 配信を無効にした設定で生成した。通常設定で取得した HTTP 応答と正本の JSON の内容も一致した。
- **残存する制約** — 自動型生成と CI での契約照合は後続タスク。

## Low — アーキテクチャ文書の作業範囲

- **指摘と原因** — アーキテクチャ文書に初期化時の型生成と空 DB 移行が残り、M1-02 の実施範囲と一致していなかった。
- **対応** — [architecture.md](architecture.md) の次工程に、M1-02 の実績、M1-03 の DB・移行・`/readyz`、後続の型生成・CI を記載した。
- **検証結果** — 実装ファイルと文書を照合した。`/readyz` は 404 であり、DB・移行・CI の追加は含まれていない。
- **残存する制約** — M1-03 の実装範囲は着手時に確認する。

## 回帰検証と再レビュー

- Linux x86_64 のクリーンな一時コピーで `npm --prefix apps/web ci`、`(cd apps/api && uv sync --locked)`、`npm --prefix apps/web run check` を実行。両ロックファイルは前後で同じ SHA-256 だった。
- `(cd apps/api && uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000)` と `npm --prefix apps/web run dev` を起動し、一時コピーで Chrome DevTools Protocol を使う検証スクリプト（`node ../browser-check.mjs`）を実行した。ループバックで API と Web の正常動作および異常表示を確認後に停止した。
- `git diff --check`、変更ファイルと相対リンク、未追跡ファイルを含む改行・空白、典型的な秘密情報パターンを確認した。専用の秘密情報スキャナーは未実施。
- 対応提出時点では4件すべて独立した再レビュー待ちだった。コミットと push は未実施。

## 第2回独立レビューと承認

- 第2回独立レビューで前回の4件をすべて Resolved と判定し、M1-03 への移行を推奨した（本会話）。Critical・High・Medium の新規指摘はなかった。
- 第2回レビューでは新規一時環境での依存導入、型検査・ビルド、API と Web の起動、実行時 OpenAPI と正本の一致、Chrome での疎通と API 停止を再確認した。ブラウザ API を無効化した環境でタイムアウトとアンマウント時のクリーンアップも再確認した。
- 残課題（Low） — `/healthz` の OpenAPI 応答スキーマに `status` の必須指定がない。現行 API は `{"status":"ok"}` を返す。[M1-03 の修正項目](development-plan.md#m1-1-の進捗)として、必須指定と契約の再生成・照合を引き継ぐ。
- 未検証 — Safari／iOS 実機、Linux x86_64 以外での初回導入、専用ツールによる秘密情報検査。
- 2026-12-23 ユーザーが、第2回レビューの4件が Resolved であり新たに Critical・High・Medium の指摘がないことを確認し、M1-02 の完了と M1-03 への移行を承認した（本会話）。承認は現在の開発段階での移行可否に関する判断であり、上記の未検証項目は引き続き未検証として扱う。

## M1-03 での引き継ぎ対応

- [HealthResponse](../apps/api/app/api/health.py) の `status` を必須にし、ハンドラーで `status="ok"` を明示して返す。[OpenAPI 契約](openapi.json)の `required` と実応答の `{"status":"ok"}` を照合した。
- `/readyz` の正常時 200 と異常時 503 も契約と実応答を照合した。契約の再生成2回に差分はなかった。[M1-03 の検証記録](database-development.md#検証記録)を参照。第3回独立レビューでも稼働中の OpenAPI と正本の一致を確認した。[独立レビュー結果](m1-03-review-response.md#第3回独立レビューと最終判定)を参照。
