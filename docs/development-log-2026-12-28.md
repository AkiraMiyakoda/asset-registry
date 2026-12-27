# 2026-12-28 開発記録

## M1-06 認可基盤

[Issue #8](https://github.com/AkiraMiyakoda/asset-registry/issues/8)・[PR #9](https://github.com/AkiraMiyakoda/asset-registry/pull/9)。管理者が [ADR-0014](adr/0014-authorization.md) の方針を承認し、Codex で権限判定と本人確認を共通化した。本人のパスワード変更に適用し、業務 API 向けの読み書きは隔離した試験環境で検証した。

[全4回の独立レビュー](reviews/m1-06-summary.md)を通じて読み取り時の失効保証、試験データの保護、ロック待ちと期限切れの観測、文書の参照を改善した。管理者は未実施の追加検証5種類を区別した上で、[M1-06 の完了とマージを承認](m1-06-verification.md#人間による最終承認)した。

M1-06 の承認後の変更は完了記録と関連文書に限定した。日英 README は [別の PR #10](https://github.com/AkiraMiyakoda/asset-registry/pull/10) で更新した。

## M1-07 認証・認可の総合検証

[Issue #11](https://github.com/AkiraMiyakoda/asset-registry/issues/11)・[PR #12](https://github.com/AkiraMiyakoda/asset-registry/pull/12)。計画承認後、Codex で要求と既存試験を対応付け、変更拒否時の状態保持、端末別の失効、MEMBER の操作、絶対期限、CSRF と入力境界の検証を補完した。

管理者は `77527b1` の[第1回独立レビュー](reviews/m1-07-summary.md)と必須 CI 7件の成功を確認し、[完了とマージを承認](m1-07-verification.md#人間による最終承認)した。必須修正は0件で、第2回レビューは不要と判断した。M107-01（Low）は Accepted。セッション作成時刻とログイン直前・直後の DB 時刻の照合は未実施で、将来のテスト保守時に追加を検討する。

承認後の変更は文書に限定し、M106-05 の受容済み制約を維持した。M1-08 は未着手で、別途指示を待つ。

## M1-08 開発環境の再現性検証

[Issue #13](https://github.com/AkiraMiyakoda/asset-registry/issues/13)。管理者は新規 VM を調達せず、既存 Linux ホスト上の隔離 clone と GitHub Actions を組み合わせる計画を承認した。新規 OS 未検証の制約を受容し、既存の品質基準を維持してポートフォリオ全体の完成を優先する。

Codex で [M1 の証跡と再現結果](m1-08-verification.md)を整理し、日英 README の初回導入・停止手順と、DB 開発手順の認証追加後の巻き戻し条件を更新した。製品・試験・契約・依存・CI は変更していない。

### M1 の完了承認

[PR #14](https://github.com/AkiraMiyakoda/asset-registry/pull/14) の [第1回独立レビュー](reviews/m1-08-summary.md)は Low 1件、必須修正0件。管理者は [M1-08 と M1 全体の完了](m1-08-verification.md#人間による最終承認)を承認し、第2回レビューは不要と判断した。Codex は任意改善 M108-01 を日英 README に反映し、稼働中の正常応答と API 停止後の再読み込みを順に確認した。修正後の独立再確認は行っていない。PR のマージには管理者の最終差分確認を要する。
