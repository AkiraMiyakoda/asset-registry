# 2026-12-30 開発記録（依存保守）

[Issue #27](https://github.com/AkiraMiyakoda/asset-registry/issues/27) ｜ [調査・更新手順と検証実績](maintenance-minimatch.md)

- [M3-01のCI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52679498231)で検出された[GHSA-p9q2-3w37-w9wr](https://github.com/advisories/GHSA-p9q2-3w37-w9wr)（CVE-2026-162207、Moderate）をmainの6503342でも確認。検出時期の理由は未確認。M3-01の設計ブランチと分離して作業した。
- 管理者の限定更新承認に基づき、Codexでnpm explainと登録情報を確認。ESLint・typescript-eslint用のminimatch 11.0.22を11.0.25へ、必須の子依存を1.1.10から1.1.13へ更新した。上位の範囲内で解決し、OpenAPI型生成経路の5.1.9を保持。ロック差分は2件、ライセンス種別の変更なし。
- 固定環境で再構築し、npm監査は1件から0件。Web・API品質、契約照合、実PostgreSQL統合89件、Chromium 21件が成功。重複除外377件、API行94.63%、Web行92.67%。負荷による悪用再現は行っていない。履歴上のM2実績を保持し、最終コミットの秘密情報検査とCI結果は保守PRで追跡する。

## 第1回独立レビューと管理者判断

2026-12-30、管理者が[PR #28](https://github.com/AkiraMiyakoda/asset-registry/pull/28)の `eddc3e561e88911b1ea2f0527c411a01592f5237` に対する[第1回独立レビュー](reviews/minimatch-summary.md)を確認した。ロックの独立再生成結果は一致し、ライセンスも整合した。固定版uvとCIの型検査対象を使用し、Chromiumの配置先を指定して再実行した。初回E2Eの個別エラー原因は未確定。独立回帰377件成功、API行94.63%、Web行92.67%、npm・Python監査の検出0件、[必須CI 7/7成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52681070355)を確認した。

管理者は指摘0件・必須修正なしの判定、限定更新による対応完了、独立回帰結果、残存リスク・未検証事項の引継ぎを[最終承認](maintenance-minimatch.md#人間による最終承認)し、第2回独立レビューは不要と判断した。Codexは公開概要と承認記録を整備し、非公開原文を既存保管先に維持してチェックサムを照合した。最終文書差分の確認後にマージ可否を別途判断する。
