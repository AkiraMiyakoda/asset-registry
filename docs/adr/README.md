# ADR 運用

認証・データ整合性・技術選定・API 互換性・運用に継続的な影響がある設計判断を記録する。[仕様書](../specification.md)を要求の正本とし、要求の変更は別途仕様書に反映する。

1. [テンプレート](template.md)を複製し、空いている連番で `NNNN-short-title.md` を作る。関連する仕様の版と要求 ID または節、Issue、代替案、判断根拠を記録する。
2. 提案中の状態でレビューし、人間の判断と日付を記録してから採択または却下に更新する。
3. 採択済みの判断を変える場合は新規 ADR を作り、採択後に旧 ADR を置換済みとし、相互に参照する。

採択済み ADR はレビューで承認された記録を追加した時点でここから参照する。初期 ADR の候補は[開発計画](../development-plan.md)で管理する。

## 採択済み ADR

[2026-12-30のM3-01最終承認](../m3-01-design.md#人間による最終承認)で0017〜0019を採択し、計19件。0015はM2の採択記録を保持し、M3の限定変更を補足した。

- [ADR-0001 アプリケーションアーキテクチャ](0001-application-architecture.md)
- [ADR-0002 フロントエンド技術スタック](0002-frontend-stack.md)
- [ADR-0003 バックエンド技術スタック](0003-backend-stack.md)
- [ADR-0004 データベースと永続化](0004-database-persistence.md)
- [ADR-0005 パッケージ管理とバージョン固定](0005-package-management.md)
- [ADR-0006 API 契約と型生成](0006-api-contract.md)
- [ADR-0007 認証・認可・セッション管理](0007-authentication-authorization.md)
- [ADR-0008 テストとコード品質管理](0008-testing-code-quality.md)
- [ADR-0009 コンテナと実行環境](0009-containers-environments.md)
- [ADR-0010 プロジェクトのライセンス](0010-project-license.md)
- [ADR-0011 準備確認の実行分離と結果共有](0011-readiness-probe.md)
- [ADR-0012 内部IDにUUIDv4を採用](0012-internal-uuid.md)
- [ADR-0013 認証の運用値とトランザクション境界](0013-auth-operation.md)
- [ADR-0014 ロール・本人性・対象リソースによる認可](0014-authorization.md)
- [ADR-0015 資産の識別・保存・編集競合](0015-asset-model.md)
- [ADR-0016 資産 API の一貫性・権限と業務監査](0016-asset-api-audit.md)
- [ADR-0017 貸出データモデル・状態整合性・版・DB権限](0017-loan-model.md)
- [ADR-0018 複数ユーザー取引・ロック順序・失効と再確認](0018-loan-transactions.md)
- [ADR-0019 貸出API・情報開示・業務監査](0019-loan-api-audit.md)
- [ADR-0020 ユーザーの編集競合・移行・列権限](0020-user-edit-token.md)
- [ADR-0021 通常利用可能なADMINの維持と管理取引](0021-admin-lock.md)
- [ADR-0022 仮資格・認証版の終端と全端末失効](0022-temporary-credentials.md)
- [ADR-0023 管理API・権限・開示と業務監査](0023-user-api-audit.md)
- [ADR-0024 監査閲覧の読取権限と開示境界](0024-audit-read-boundary.md)

[2026-12-30のM3-05最終承認](../m3-05-design.md#人間による最終承認)で0020〜0023を採択し、計23件。0020は0013の初期CLI導入時の判断を保持し、管理APIによる登録に必要な列だけをINSERT禁止の例外とする。

[2026-12-31の採択記録](../design/m4-1/adoption.md)で0024を採択し、計24件。0014の同一接続・同一取引と0016の監査原表への追記限定を維持し、監査閲覧用の限定ビュー参照を補足する。画面とAPIは将来設計であり未実装。
