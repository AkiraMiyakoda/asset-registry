# minimatch 11系の依存保守

2026-12-30 ｜ [Issue #27](https://github.com/AkiraMiyakoda/asset-registry/issues/27) ｜ [仕様 v0.1.0](specification.md) 第10・13・14節、[ADR-0005](adr/0005-package-management.md)、[品質ゲート](test-strategy.md#品質ゲート)

## 検出と影響範囲

M3-01の[必須CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52679498231)でDependency auditが失敗した。[GitHubの公開情報](https://github.com/advisories/GHSA-p9q2-3w37-w9wr)ではGHSA-p9q2-3w37-w9wr（CVE-2026-162207、Moderate）の対象は11.0.0以上11.0.25未満。基準mainの650334217e6e57795a4d6e53648acab8a0d79deeからWebのpackage.json、package-lock.json、.npmrcを取り出し、npm ciとnpm auditで同じ1件を確認した。設計文書の変更とは独立に対処する。過去の検出時期の違いの理由は未確認。

npm explain minimatch、npm ls --all --jsonとロックを更新前後で照合した。すべて開発用の推移依存で、Webの製品実行時依存からの経路はない。開発・CIでも監査を継続する。実際の入力からの到達性や負荷の再現は検証していない。

|経路（Webから）|直上が要求するminimatch|更新前 → 更新後|
|---|---|---|
|eslint 10.17.0|^11.0.5|11.0.22 → 11.0.25|
|eslint → @eslint/config-array 0.23.7|^11.0.5|同上|
|typescript-eslint 8.77.0 → @typescript-eslint/typescript-estree 8.77.0（parser等経由も含む）|^11.0.1|同上|
|openapi-typescript 7.13.0 → @redocly/openapi-core 1.34.25|5.1.9固定|5.1.9を維持|

## 限定更新

管理者が11系の修正版への限定更新を承認した。Node.js 24.24.0は両版のエンジン条件を満たす。npm 11.21.3で通常の対象指定更新を一時領域で試すと11.0.31が選ばれたため、最初の修正版に絞った。[11.0.25の登録情報](https://registry.npmjs.org/minimatch/11.0.25)では子依存 @isaacs/nonrecursive-glob-match の要求が ^1.1.10 から ^1.1.13 に上がる。1.1.10では満たせないため[1.1.13](https://registry.npmjs.org/%40isaacs%2Fnonrecursive-glob-match/1.1.13)も必要となる。新規パッケージ追加なし。

基準版のWebディレクトリを一時領域に再構成し、次のコマンドでロックを生成した。公開時刻指定は生成時だけに使用した。現時点の監査対象やCI条件は変えていない。

```sh
npm ci --no-fund
npm update minimatch --package-lock-only --ignore-scripts --before=2026-12-25T21:30:00Z --no-fund
```

別の一時領域からの再生成でもバイト単位で一致した。ロック差分は上記2件のversion・resolved・integrityと子依存の要求範囲だけ（7行追加・7行削除）。レジストリのintegrity、ライセンス表示と照合し、両者のLICENSE.mdは各旧版と同一のBlueOak-1.0.0。5.1.9はISCのまま。[第三者ライセンス](third-party-licenses.md#npm)の2件を更新した。直接依存、overrides、製品、API、固定ランタイム、CI・品質基準は変更していない。

## 検証

- 固定ツールを一時領域に用意してuv 0.13.9・CPython 3.14.11でuv sync --lockedを実行。scripts/check-runtime.sh成功。更新後のapps/webでnpm ci、npm auditが成功し検出0件。scripts/check-dependencies.shも成功し、Pythonは68件・スキップ0件・検出0件。
- Webのnpm run check（整形・Lint・型・ビルド）、npm run test:coverageが成功。79件、行481/519（92.67%）。APIはRuff検査・整形確認、mypy、pytest tests/unitが成功（188件、警告1件）。scripts/check-contract.shでOpenAPI・TypeScript生成型とも差分なし。
- scripts/test-db.sh のintegration、coverage、e2eを隔離Docker環境で実施。実PostgreSQL統合89件、API合算277件、Chromium 21件が成功。API行1,023/1,081（94.63%）。Webを含む重複除外合計は277＋79＋21＝377件で、[M2基準](m2-04-verification.md#人間による最終承認)と一致した。既存の未検証範囲は維持した。
- 承認対象の秘密情報検査は検出なし。[必須CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52681070355)は7/7成功。公開成果物4件の再集計結果もローカル実測と一致した。

## 人間による最終承認

2026-12-30、管理者は[PR #28](https://github.com/AkiraMiyakoda/asset-registry/pull/28)の `eddc3e561e88911b1ea2f0527c411a01592f5237` について、[第1回独立レビュー公開概要](reviews/minimatch-summary.md)に示す2件の限定更新、ロックの独立再生成、ライセンス照合、通常回帰377件成功と監査結果を確認し、脆弱性対応の完了を承認した。指摘0件、必須修正なしの判定を受け、第2回独立レビューは行わない。

初回E2Eの個別エラー原因は未確定。管理者は[検証環境の調整と再実行](reviews/minimatch-summary.md#独立検証の経緯)を含む結果を受け入れ、残存リスクと未検証事項の引継ぎを承認した。[開発記録](development-log-2026-12-30-maintenance.md)と公開概要を含む最終文書差分の確認およびマージの承認は別に行う。
