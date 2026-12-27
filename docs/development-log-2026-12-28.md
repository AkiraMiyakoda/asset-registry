# 2026-12-28 開発記録

## M1-06 認可基盤

[Issue #8](https://github.com/AkiraMiyakoda/asset-registry/issues/8)・[PR #9](https://github.com/AkiraMiyakoda/asset-registry/pull/9)。管理者が [ADR-0014](adr/0014-authorization.md) の方針を承認し、Codex で権限判定と本人確認を共通化した。本人のパスワード変更に適用し、業務 API 向けの読み書きは隔離した試験環境で検証した。

[全4回の独立レビュー](reviews/m1-06-summary.md)を通じて読み取り時の失効保証、試験データの保護、ロック待ちと期限切れの観測、文書の参照を改善した。管理者は未実施の追加検証5種類を区別した上で、[M1-06 の完了とマージを承認](m1-06-verification.md#人間による最終承認)した。

Codex による承認後の変更は完了記録と関連文書に限定する。日英 README は [別の PR #10](https://github.com/AkiraMiyakoda/asset-registry/pull/10) で扱う。M1-07 は未着手で、別途指示を待つ。
