# ADR-0002 フロントエンド技術スタック

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第6・7・10節、D-03
- 要求 UI-001〜UI-010、NFR-006、NFR-008、NFR-009

## 背景と判断が必要な理由

ログイン後の操作を中心とする管理画面を作る。選定基準は安定版のサポート、型生成・Lint・テストの互換性、同一オリジン配信の容易さ。

## 選択肢

- React と Vite の SPA。静的成果物を配信でき、UI と API の責務を分離しやすい。
- Next.js 等の SSR 構成。公開ページの検索流入や SSR が必要になれば有用だが、初期の業務画面に追加の Node 本番ランタイムを要する。
- TypeScript 6.0 / 7.x。6.0 は lint の対応範囲内だが現在の型生成器が公表する peer 範囲外。7.x の安定版は型生成器と typescript-eslint の両方の範囲外。

## 提案・判断

| 技術 | 推奨系列 | 確認根拠 |
| --- | --- | --- |
| Node.js | 24.x LTS | 既存 LTS の実績を優先。2028年4月末まで更新予定。22.x より保守期間に余裕があり、26.x への移行は依存と実行環境を揃えて評価する |
| TypeScript | 5.9.x | 安定版 5.9.3 を確認。openapi-typescript 7.13.0 の `^5.x` と typescript-eslint の `>=4.8.4 <6.1.0` の共通範囲 |
| React / React DOM | 19.3.x | 公式の 19.3 系。両者と React 型定義のメジャーをそろえ、Testing Library の React 19 対応範囲で使う |
| Vite | 8.4.x | 確認時点で通常パッチ対象。8.4.0 の Node 要件 `^20.19.0 || >=22.12.0` に 24.x が含まれる |
| @vitejs/plugin-react | 6.4.x | 6.4.0 の Node 範囲は Vite 8.4.0 と同じで、Vite peer は `^8.0.0` |

React のクライアント描画と通常の Vite ビルドを使う。明示的な型検査は `tsc --noEmit` を使う。ブラウザ対応は PC とスマートフォンの対象を実装時に確認する。

## 影響と検証

静的配信が容易になる一方、クライアントルーティングのフォールバック、通信エラー表示、アクセシビリティは Web 側で扱う。Vite のネイティブ依存を含む Linux ビルドとブラウザ試験は未実施。型生成器の対応拡大、Vite 8.4 の通常保守終了、Node 24 の保守終了、対応ブラウザの変更時に見直す。React・TypeScript の固定 EOL 日付は確認できず、リリース・互換情報で追跡する。

## 参考資料

2026-12-23 確認。[Node.js リリース](https://nodejs.org/en/about/previous-releases)、[Node 24 LTS の告知](https://nodejs.org/en/blog/release/v24.11.0)、[TypeScript 5.9](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-9.html)、[TypeScript 7.0](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/)、[React バージョン](https://react.dev/versions)、[Vite サポート](https://vite.dev/releases)、[Vite 8.4.0 メタデータ](https://registry.npmjs.org/vite/8.4.0)、[React プラグインのメタデータ](https://registry.npmjs.org/@vitejs%2fplugin-react/6.4.0)、[typescript-eslint 対応範囲](https://typescript-eslint.io/users/dependency-versions/)、[型生成器のメタデータ](https://registry.npmjs.org/openapi-typescript/7.13.0)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
