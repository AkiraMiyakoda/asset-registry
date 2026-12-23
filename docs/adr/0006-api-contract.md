# ADR-0006 API 契約と型生成

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第6〜8・10・14節
- 要求 FR-002、FR-005、FR-012、FR-013、NFR-008、NFR-009

## 背景と判断が必要な理由

Web と API が共通契約を参照し、レビューで破壊的変更を検出できるようにする。選定基準は型の重複管理、契約差分の可読性、CSV や認証の表現、生成の再現性。

## 選択肢

- チェックインした OpenAPI と FastAPI からの決定的な出力を照合。変更をレビューしやすく、FastAPI から型の重複入力を抑えられる。
- OpenAPI を手編集し Python サーバーコードを生成。仕様策定の独立性は高いが、生成サーバーの構造と追加調整が初期の負担となる。
- TypeScript 型を手書き。導入は簡単だが契約とのずれが見逃されやすい。

## 提案・判断

承認済みの `docs/openapi.json`（OpenAPI 3.1 系）を API 契約の正本とする。変更は要求と契約差分をレビューし、FastAPI の明示的なリクエスト・応答モデル、共通エラー、操作 ID とセキュリティ定義から契約候補を出力する。契約生成は DB 接続や秘密情報を要さず、順序を正規化する。JSON の他に CSV、Cookie セッションと CSRF ヘッダー、各ステータスを明示する。

`openapi-typescript` 7.13.x を固定し、契約から生成した型を `apps/web/src/api/generated/` にコミットする。型生成器の 7.13.0 は TypeScript 5.x を要求する。通常 API は型付きの `openapi-fetch` 0.17.x と同一オリジンの相対 URL を使い、CSRF・エラー処理を共通化する。CSV は同じ契約を参照し、multipart や Blob の変換を専用関数に閉じ込める。生成型は手動編集しない。

## 影響と検証

CI は正規化した FastAPI 出力と契約を比較し、型を再生成して差分が残れば失敗させ、Web 型検査と契約テストも行う。既存利用者への互換性は、基準ブランチからのパス・操作・必須項目・応答変更を PR で確認する。型検査で表現できない認可や CSV の実動作は統合テストで検証する。生成器・クライアントの完全版での互換検証は初期化後に実施する。複数クライアントへの配布や、現行ツールがスキーマ機能に追従できない場合に見直す。

## 参考資料

2026-12-23 確認。[OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.0)、[FastAPI の OpenAPI 出力](https://fastapi.tiangolo.com/how-to/extending-openapi/)、[openapi-typescript](https://openapi-ts.dev/introduction)、[7.13.0 の peer 依存](https://registry.npmjs.org/openapi-typescript/7.13.0)、[openapi-fetch](https://openapi-ts.dev/openapi-fetch/)、[0.17.0 メタデータ](https://registry.npmjs.org/openapi-fetch/0.17.0)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
