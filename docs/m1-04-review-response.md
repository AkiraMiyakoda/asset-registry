# M1-04 第1回独立レビュー対応

レビュー対象は `0cfcc501d394ac18cfd3a84956ef213be924e0f5`。管理者が Critical 0、High 0、Medium 4、Low 2の結果を確認し、6件を修正対象とした。[PR #2](https://github.com/AkiraMiyakoda/asset-registry/pull/2)

| ID | 原因と修正 | 変更箇所と再検証 |
| --- | --- | --- |
| M104-01 | 終了したAPIが後続E2Eに引き継がれた。停止を含む試験を `try/finally` で囲み、APIヘルスチェック完了まで待って復旧し、Web経由の疎通も確認する。Webへ固定の内部サービス名で接続するため、APIの動的なホストポートを保持する必要がない。 | `apps/web/e2e/health.spec.ts`、`scripts/test-db.sh`。標準E2Eと `./scripts/test-db.sh e2e --repeat-each=2` で標準2件、反復4件が成功。Compose v2.40.3でもビルドから反復4件まで成功。 |
| M104-02 | Git履歴の既定表示ではマージコミットの差分を出力しない。全到達履歴・PR範囲の両方に `--diff-merges=separate` を指定し、親ごとの差分を検査する。追跡ファイルの別検査も維持した。 | `scripts/check-secrets.sh`。隔離ローカルGitに検査専用の無害なマーカーを含むマージを作り、固定版Gitleaks 8.30.1で両履歴範囲が検出し、マーカーが出力に含まれないことを確認した。公開リポジトリには検証用コミットを送っていない。 |
| M104-03 | 元のキャンセル試験は2件目の参加前に1件目を取り消せた。2件が同じタスクに入るまで同期し、1件だけを取り消して残りの成功、起動1回、待機0件を確認する。実PostgreSQLでは12件を同じ未完了タスクに同期し、ロック待ちのDBセッションと実生成プロセスが各1件であることを確認する。 | `apps/api/tests/unit/test_readiness.py`、`apps/api/tests/fault/test_readiness_faults.py`。API単体21件成功。実DBの12件は全件200。 |
| M104-04 | 無応答の前提条件と、DB停止中の回収確認が不足していた。新規接続はTCP受理と切断を観測する。確立済み接続はアプリロールの認証済みセッションが移行履歴をロック待ちしていると確認してからDBを一時停止する。 | `apps/api/tests/fault/test_readiness_faults.py`、`scripts/test-db.sh`。新規接続の無応答は2.332秒、認証済み接続の停止中は12件が503、グループ4.013秒。停止解除前に子のSIGKILL終了・回収と待機0件を確認し、復旧後に200とDBセッション0件を確認。 |
| M104-05 | Composeの通常停止・削除時にプロジェクトでビルドしたイメージが残った。固有名の検証プロジェクトに `down --volumes --rmi local` を実行する。テストは専用プロセスグループで待機し、シグナル時にはそのグループを終了させてからComposeを回収する。 | `scripts/test-db.sh`。成功・意図的なローカル失敗（終了17）・テスト実行中のSIGTERM（終了143）の各経路で、該当プロジェクトのイメージ、コンテナ、ネットワーク、ボリュームが残っていないことを確認した。 |
| M104-06 | アーキテクチャに型生成と契約照合を後続扱いする記述が残っていた。稼働済みのCIと生成物の関係を記録し、独立レビューで確認されたCompose v2のビルドと専用スキャナーの実績を追記した。 | `docs/architecture.md`、本記録、`docs/m1-04-verification.md`。過去の結果は保持した。 |

## コマンドと試験境界

秘密情報検査は `gitleaks git --redact=100 --log-opts="--all --diff-merges=separate" .`、PRでは `gitleaks git --redact=100 --log-opts="--diff-merges=separate BASE..HEAD" .`、追跡済みの現在ツリーは `git archive HEAD` の展開先に `gitleaks dir --redact=100` を実行する。

実障害試験ではComposeのAPIを起動せず、テストプロセス内の本番ASGIライフサイクルと実際の子プロセスを使う。子プロセスの生成と待機タスクはテスト側で観測する。ADR-0011の子の実行期限4秒、要求待機期限・応答目標5秒には変更がない。

## 修正後のローカル回帰

Web・APIの整形、Lint、型検査、Webビルド、OpenAPIと生成型の照合は成功。Web単体9件（行88.00%）、API単体21件（行89.50%）、実PostgreSQL統合4件、実障害3件が成功した。依存監査の検出は0件。pip-auditは61件、検査不能によるスキップ0件。

## 前回CIの根拠と残存課題

[レビュー対象のCI実行](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/51402706181)は7件成功。ログのRunner Imageは `ubuntu-24.04`、参照された[イメージ搭載ソフトウェア一覧](https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/Ubuntu2404-Readme.md)はイメージ `20261129.29.1` と Docker Compose `2.38.2` を記録している。Dockerビルドを含む統合・E2Eジョブが成功し、Compose v2のイメージビルドを検証済みとする。Gitleaksジョブでも全到達履歴・PR範囲・追跡ファイルを検査し検出0件だった。

未検証6件は引き継ぐ。複数ワーカー実機、長時間集中負荷、OSによる子プロセス回収の大幅な遅延、Linux x86_64以外の初回導入、Safari/iOS実機、移行タイムアウト5分の実時間試験。ローカルの実障害試験とGitHubの週次・手動障害ワークフローは別に記録する。

第2回独立レビューでは、E2Eの終了復旧と反復、マージ差分のマスク、12件の同一タスク共有、DB一時停止中の回収順序、成功・失敗・中断時の削除範囲を確認する。完了承認は人間が行う。
