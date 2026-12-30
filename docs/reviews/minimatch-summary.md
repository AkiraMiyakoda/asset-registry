# minimatch 依存保守 第1回独立レビュー公開概要

2026-12-30 ｜ [Issue #27](https://github.com/AkiraMiyakoda/asset-registry/issues/27)・[PR #28](https://github.com/AkiraMiyakoda/asset-registry/pull/28) ｜ 対象 [eddc3e561e88911b1ea2f0527c411a01592f5237](https://github.com/AkiraMiyakoda/asset-registry/commit/eddc3e561e88911b1ea2f0527c411a01592f5237)

第1回独立レビューの指摘は0件（必須修正・任意改善とも0件）。対象は[依存保守](../maintenance-minimatch.md)とその検証記録。M3-01の設計は対象外。

## 更新範囲と再現性

[GHSA-p9q2-3w37-w9wr](https://github.com/advisories/GHSA-p9q2-3w37-w9wr)（CVE-2026-162207、Moderate）に対し、minimatch 11.0.22を最初の修正版11.0.25へ更新した。子依存の要求が ^1.1.13 に上がるため、@isaacs/nonrecursive-glob-match も1.1.10から1.1.13へ更新した。独立検証で上位の依存範囲、変更がこの2件に限られること、別経路の5.1.9が維持されることを確認した。

基準mainの6503342から[記録した手順](../maintenance-minimatch.md#限定更新)で独立に再生成したpackage-lock.jsonは、対象コミットのものとcmpで一致した。npm ci、レジストリの配布情報と整合性値、[ライセンス記録](../third-party-licenses.md#npm)を照合した。更新した2件のライセンス本文はそれぞれ旧版と同一でBlueOak-1.0.0。5.1.9はISCを維持した。

## 独立検証の経緯

- 隔離環境で初回の依存同期が拒否されたため、固定版uv 0.13.9で同期し直し、uv sync --lockedとランタイム検査に成功した。mypyは初回に対象引数が不足していたため、CIと同じapp・migrations・scripts・testsを指定して合格した。API単体ではTestClient関連の非推奨警告が1件あった。
- 初回のChromium E2Eは21件がエラーとなった。隔離先のブラウザ配置パスが未指定だった。PLAYWRIGHT_BROWSERS_PATHで配置先を明示して再実行すると21件すべてが成功した。**初回の個別エラー原因は未確定**であり、配置先の未指定だけが原因とは断定しない。
- Web・API品質検査、OpenAPI・生成型照合に合格。npm監査は基準mainのModerate 1件から0件になり、Python監査は68件中検出・スキップとも0件。秘密情報検査で検出なし。

|最終結果|独立実測|
|---|---:|
|API単体・実PostgreSQL統合・合算|188件・89件・277件|
|Web単体・Chromium E2E|79件・21件|
|重複除外後の通常回帰|377件成功、失敗・エラー・スキップ0件|
|API行カバレッジ|94.63%（1,023/1,081行）|
|Web行カバレッジ|92.67%（481/519行）|

[承認対象SHAの必須CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52681070355)は7/7成功。独立レビューでは公開成果物4件のダイジェスト、ZIPの整合性、JUnitとカバレッジの明細を照合した。検査した代表的な機密情報パターンへの一致はなかった。

## 判断と引継ぎ

管理者は更新内容と独立回帰結果を承認し、必須修正なし、第2回独立レビュー不要と判断した。[最終承認記録](../maintenance-minimatch.md#人間による最終承認)を参照。実入力での到達性、負荷による再現、過去の検出時期の差の理由は未確認。M106-05の追加5種類は受容済み・未実施、M107-01はAccepted・改善未実施のまま。実BFCache復元、12時間の実経過、新規OSなどの既存の未検証範囲を維持する。
