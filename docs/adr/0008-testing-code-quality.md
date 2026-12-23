# ADR-0008 テストとコード品質管理

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第11・13・14節、D-08
- 要求 NFR-003〜NFR-011

## 背景と判断が必要な理由

品質ゲートを PC と CI で再現し、権限・並行処理・障害時の整合性を確認する。選定基準は[テスト戦略](../test-strategy.md)への適合、型・ビルドとの互換性、運用する検査の負担。

## 選択肢

- ESLint / typescript-eslint、Prettier、Ruff、mypy。各ツールの検査責務が明確で、CI で独立して結果を確認できる。
- Biome の統合構成、または Python の Black＋Flake8。前者は設定を集約できるが型情報を利用した lint を含め採用時に対応確認が要る。後者でも検査できるが Ruff で共通化できる設定を分けて管理することになる。
- Vitest / Testing Library、pytest、Playwright。Vite 設定を共用し、Python 統合とブラウザの検証を分担できる。Jest や別の E2E ランナーも候補だが、変換やブラウザ管理を追加する利益は現時点で小さい。

## 提案・判断

- Web は ESLint 10.x（公式の現行系列。10.17.0 の Node 範囲に 24 が含まれる）、typescript-eslint 8 系、Prettier、`tsc --noEmit`。API は Ruff の lint と format、mypy。機能変更のテストは Vitest 5.1.x と Testing Library React 16.3.x、pytest、Playwright の安定版を使う。Vitest 5.1.2 のメタデータは Node 24 と Vite 8 を含み、Testing Library React 16.3.3 は React 19 を許容する。Playwright 本体とブラウザ用イメージまたはブラウザ配布を同一リリースで固定する。
- Vitest の V8 カバレッジと pytest-cov を使い、仕様の暫定行目標と除外方針を[テスト戦略](../test-strategy.md)に従って適用する。生成クライアントの除外パスは実際の設定とともにテスト戦略へ反映する。
- 統合テストは Alembic で用意した実 PostgreSQL を使用する。ワーカーごとに DB を分け、各テストのデータは専用スキーマまたは初期化済みの専用 DB で分離する。並行ケースは独立した接続で同じ対象を操作し、コミット後の状態を検証する。E2E は専用 DB と架空の固定フィクスチャで開始し、テスト間で貸出状態やセッションを引き継がない。
- GitHub Actions ではフォーマット、Lint、型検査、単体・統合・主要 E2E、契約再生成、新規 DB 移行、ビルド、依存・秘密情報の検査を行う。依存は npm audit と pip-audit をロックで同期した対象に実行し、秘密情報は Gitleaks で変更と初回の履歴を確認し、検出値をマスクする。重大な結果の扱いは既存の品質ゲートに従う。

## 影響と検証

検査範囲が明示できる一方、ブラウザと DB を使う検証時間が増える。生成した結果は提出時点の対象コミット・ツール版・実行コマンドと併せて記録する。各ツールの完全版、D-08 の暫定基準承認、CI 実行時間は未確定。保守終了や peer 範囲の変更、CI の実測時間、誤検知が継続する場合に見直す。

## 参考資料

2026-12-23 確認。[typescript-eslint 依存情報](https://typescript-eslint.io/users/dependency-versions/)、[ESLint サポート](https://eslint.org/version-support/)、[ESLint 10.17.0 メタデータ](https://registry.npmjs.org/eslint/10.17.0)、[Prettier](https://prettier.io/docs/)、[Ruff](https://docs.astral.sh/ruff/)、[mypy](https://mypy.readthedocs.io/en/stable/)、[Vitest 5.1.2 メタデータ](https://registry.npmjs.org/vitest/5.1.2)、[Testing Library React 16.3.3 メタデータ](https://registry.npmjs.org/@testing-library%2freact/16.3.3)、[pytest](https://docs.pytest.org/en/stable/)、[Playwright イメージ](https://playwright.dev/docs/docker)、[pip-audit](https://github.com/pypa/pip-audit)、[Gitleaks](https://github.com/gitleaks/gitleaks)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
