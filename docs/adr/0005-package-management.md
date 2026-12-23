# ADR-0005 パッケージ管理とバージョン固定

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第10・13・14節、D-03
- 要求 NFR-003、NFR-008、NFR-009、NFR-012

## 背景と判断が必要な理由

ローカル、CI、イメージで同じ依存を解決できるようにする。選定基準はロックの厳格さ、構成の少なさ、ツールの再現性。

## 選択肢

- npm / pnpm。両方ともロック付きの CI インストールが可能。pnpm のストアとワークスペースには複数 JS パッケージで利点がある。JavaScript パッケージ一つの段階では npm の導入が簡単。
- uv / pip＋venv＋pip-tools / Poetry。pip 系は標準に近いが複数のコマンドと入出力を揃える必要がある。Poetry もロックを持つが、今回は Python 選択・仮想環境・依存同期をまとめられる uv を推奨する。

## 提案・判断

Node は npm 11.x、Python は uv の安定版を採用候補とする。Node の完全バージョンをルートの `.node-version`、Python の完全バージョンを `apps/api/.python-version` に書く。CI は明示的にファイルを読み、イメージのタグ・ダイジェストと実行時バージョンを照合する。npm の完全版は `packageManager` に記録し、表示値を CI で検査する。uv は同一の完全版を CI とコンテナのツール指定に使用する。バージョンの完全固定は初期化時の解決と検証後に行う。

- `apps/web/package-lock.json` と `apps/api/uv.lock` をコミットする。CI は `npm ci` と `uv sync --locked` を使用し、ロック不整合は失敗とする。デモ用 Python イメージは開発依存を外して同期する。
- 依存、ツール、イメージ更新はレビュー可能な PR にまとめ、マニフェスト・ロック・イメージ参照を同時に更新する。通常更新は月次で確認し、セキュリティ修正は影響に応じて前倒しする。差分、ライセンス、テスト、ビルドを確認する。

## 影響と検証

ロックがあっても環境固有のプラットフォーム依存は残る。Linux の対象アーキテクチャで再構築し、ロックの自動変更がないことを確認する。npm 11.0.0 の Node 範囲に 24 が含まれることはメタデータで確認済み。uv の完全版、固定方法とクリーンインストールの組合せは初期化時に確認する。JS パッケージの分割、ロック解決の再現性低下、ツールの保守終了時に見直す。

## 参考資料

2026-12-23 確認。[npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci/)、[npm 11 の Node 要件](https://registry.npmjs.org/npm/11.0.0)、[pnpm install](https://pnpm.io/cli/install)、[uv のロックと同期](https://docs.astral.sh/uv/concepts/projects/sync/)、[uv の Python 管理](https://docs.astral.sh/uv/concepts/python-versions/)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
