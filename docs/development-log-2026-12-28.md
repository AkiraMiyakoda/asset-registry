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

## M2-01 資産管理の設計

[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15)。M1 完了の `83d0287` を基準に、管理者が D-M2-01〜12、全状態での ADMIN による基本情報訂正、自由入力を複製しない監査、待機後と確定直前の再確認を承認した。

Codex で既存の認可・監査制約と試験を照合し、[保存と競合](adr/0015-asset-model.md)、[API と監査](adr/0016-asset-api-audit.md)、[契約案・画面と要件対応](m2-01-design.md)、[検証計画](test-strategy.md#m2-資産管理の検証計画)を整理した。文書の相対参照を静的に確認。数値上限の応答、既存監査行との整合、試験の所有判定、画面復帰時の状態破棄を独立設計レビューに引き継ぐ。

製品・テスト・DB・正式 OpenAPI・依存・CI は変更していない。移行と業務試験は未実施。文書 PR の必須 CI は既存機能の回帰確認として扱う。M2-01 の最終承認と M2-02 の開始判断は別途。

### M2-01 第1回独立設計レビューへの対応

管理者の指示で [PR #16](https://github.com/AkiraMiyakoda/asset-registry/pull/16) の [M201-01〜04](m2-01-review-01-response.md) を文書に反映した。Codex がセッションと履歴、ホストのアクセスログ、書き込み再確認、版と空白の処理境界を整理。API と起動設定は M2-02、Web は M2-03 の予定。実装変更は行わず、両 ADR は提案中のまま限定的な第2回レビューに引き継ぐ。

### M2-01 の最終承認

[第2回独立設計レビュー](reviews/m2-01-summary.md)で、対象 `efe08ff` の M201-01〜04 は設計上すべて Resolved、新規指摘・必須修正0件。管理者は両 ADR を正式採択し、[M2-01 の完了](m2-01-design.md#人間による最終承認)を承認した。第3回は不要。Codex が公開概要と採択記録を整備し、契約・実装・試験を変更せず [M2-02・03 の検証事項](test-strategy.md#m2-資産管理の検証計画)を引き継いだ。新機能の動作は未検証。M2-02 は別途指示待ち。

## M2-02 資産管理 API

管理者が [Issue #17](https://github.com/AkiraMiyakoda/asset-registry/issues/17) の実装、自己検証とドラフト PR 作成を承認。基準は `fb6d12d`。Codex が ADR-0015・0016 に沿って資産表、列権限、監査、資産4操作と認証拡張を実装し、OpenAPI、生成型、テスト、日英 README と運用手順を更新した。依存・ランタイム・CI・品質基準は維持。

[自己検証と制約](m2-02-verification.md) を記録。初回実装時点では独立レビューと人間の最終承認は未実施。M2-03 への着手は別途判断する。

### M2-02 第1回レビューへの対応

管理者が指摘4件の修正と限定再レビューへの提出を承認。Codex が試験データの一括回収、競合対象 PID の照合、条件付き更新0行時の409、公開 API 範囲の記述を修正した。[対応と検証](m2-02-review-01-response.md) を参照。設計・依存・CI・品質基準は維持。解消判定は第2回独立レビューに委ねる。

### M2-02 の最終承認

[第2回独立レビュー](reviews/m2-02-summary.md)で修正後の `c5c50ee` を検証。自動テスト286件と必須 CI 7件が成功し、新規指摘はなかった。管理者は M202-01〜04 の解消と残存リスクを確認し、追加修正・第3回レビューは不要と判断した。[M2-02 の完了](m2-02-verification.md#人間による最終承認)と [PR #18](https://github.com/AkiraMiyakoda/asset-registry/pull/18) のマージを承認。Codex が公開用概要と関連文書を更新した。M2-03 は未着手。

## M2-03 資産管理画面

- 管理者の着手指示に基づき、Codex が [Issue #21](https://github.com/AkiraMiyakoda/asset-registry/issues/21) で承認済み設計と契約を照合し、日本語の一覧・検索・詳細・登録・編集、本人確認と履歴復元を実装した。
- [自己検証と画面例](m2-03-verification.md)に実測と模擬の区別、試験データの回収条件、未検証事項を記録した。製品 API・DB・品質基準の変更なし。
- 独立レビューと管理者の最終判断を待つ。M2-04 は未着手。

### M2-03 第1回独立レビューへの対応

管理者が M203-01・02 の必須修正と M203-03・04 の改善を承認した。実装担当の Codex が試験 DB の保護、最終本人確認の401、編集競合時の比較、入力欄の境界を修正し、[再検証結果](m2-03-review-01-response.md)を記録した。解消判定は第2回独立レビューに委ねる。M2-03 の完了承認と M2-04 への移行は保留。

### M2-03 最終承認

管理者が [第2回独立レビュー](reviews/m2-03-summary.md)の全4件 Resolved・新規指摘0件と最適化 Python での実 PostgreSQL 追加検証を確認し、[M2-03 の完了と PR #22 のマージ](m2-03-verification.md#人間による最終承認)を承認した。追加修正と第3回レビューは不要。通常回帰354件に追加検証は重複加算していない。Codex は承認後の変更を公開用文書に限定した。M2-04 は別途指示待ち。

## M2-04 ダッシュボード実装と M2 総合検証

管理者の着手承認に基づき、Codex が Issue #23、m2-04-dashboard で集計 API、契約・生成型、画面、試験、画面例と文書を更新した。[通常回帰377件と要求対応](m2-04-verification.md)、[1万資産の SQL 予備測定](m2-04-performance.md)を記録した。DB・依存・認可方式・品質基準は維持した。M2-04 と M2 全体は独立レビュー・管理者承認待ち。
