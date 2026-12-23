# 開発記録 2026-12-24

## M1-05 ユーザーモデル・認証基盤

[Issue #5](https://github.com/AkiraMiyakoda/asset-registry/issues/5)・[PR #6](https://github.com/AkiraMiyakoda/asset-registry/pull/6)・[開発計画](development-plan.md)

[仕様書 v0.1.0](specification.md) の FR-001・002・015、UI-001・010、NFR-001〜003・007〜009・011、AC-01・11 の認証範囲を完了した。[ADR-0012](adr/0012-internal-uuid.md) と [ADR-0013](adr/0013-auth-operation.md) に従い、ユーザー、PostgreSQLセッション、試行制限、認証監査、初期管理者CLI、認証APIと日本語画面を整備した。

Codex を使って設計・実装・検証と独立レビューを行い、[第1回](reviews/m1-05-review-01.md)、[第2回](reviews/m1-05-review-02.md)、[第3回](reviews/m1-05-review-03.md) の指摘に対応した。[第4回](reviews/m1-05-review-04.md) で M105-01〜16 は全件 Resolved、新規指摘0件。[承認対象の必須CI7件](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/51439774733) が成功し、管理者は対象 `a1a56bb` の完了とマージを承認した。

[確定した検証結果と引き継ぎ](m1-05-verification.md#人間による最終承認) に実測値と未検証事項を記載した。M1-06 の業務認可には未着手。
