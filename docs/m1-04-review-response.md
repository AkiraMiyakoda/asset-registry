# M1-04 独立レビューと承認記録

## 第1回独立レビュー対応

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

## 第2回独立レビューと最終承認

2026-12-24、管理者は Codex による第2回独立レビュー、独立回帰検証と [CI 7件の成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/51406919361)を確認し、本会話で M1-04 の完了を承認した。第3回レビューは不要と判断した。対象は [Issue #1](https://github.com/AkiraMiyakoda/asset-registry/issues/1)・[PR #2](https://github.com/AkiraMiyakoda/asset-registry/pull/2) の修正コミット `b8446cd79307df0a9c9330b63a799b6ab6ba1699`。仕様 v0.1.0 第11・14節と ADR-0011 に照らし、前回指摘6件は全件 Resolved、新規指摘は Critical・High・Medium・Low 各0件。完了記録を含む先端の CI は PR で追跡する。

| 指摘 | 独立再検証の結果 |
| --- | --- |
| M104-01 | Chromium 標準2件、反復4件成功。API 停止直後にローカルでエラーを注入した場合も、動的ポート変更後に Web 経由で復旧し、後続の正常系が成功した。 |
| M104-02 | 隔離 Git で既存マージのツリーをローカル置換し、無害なマーカーを全履歴・PR 範囲で検出した。出力はマスク済み。通常の履歴・PR 範囲・追跡ファイルは検出0件。 |
| M104-03 | 同一タスクに参加した2要求の一方をキャンセルし、残りの成功、起動1回、待機0件を確認。単体で20要求中200が16件、503が4件。実 DB で12要求が子1件を共有し全件200（0.443秒）。 |
| M104-04 | TCP 受理後の無応答は503（2.376秒）。実 DB の認証済みロック待ちを確認して一時停止し、12件とも503（グループ4.012秒）。解除前に子の強制終了・回収と待機0件、復旧後に200とセッション・待機各0件を確認。 |
| M104-05 | 成功、ローカル失敗、SIGTERM の各経路で専用コンテナ・ネットワーク・ボリューム・イメージ・検証プロセス・一時資格情報の残留なし。既存イメージ一覧も前後一致。 |
| M104-06 | 型生成・契約照合の記述、秘密情報検査と Compose v2 ビルドの証跡、未検証6項目を確認。対象 CI の統合・E2E ログで Compose 2.38.2 を直接確認した。 |

### 独立検証の環境と範囲

Ubuntu 26.04.1 LTS x86_64、Docker Engine 29.10.2、Compose 5.8.1、PostgreSQL 18.7、Node.js 24.24.0、npm 11.21.3、CPython 3.14.11、uv 0.13.9、Vitest 5.1.2、pytest 9.2.0、Playwright 1.66.1、Chromium Headless Shell 161.0.8219.4、Gitleaks 8.30.1。

隔離クローンで [README の品質検査](../README.ja.md#品質検査)と `./scripts/check-runtime.sh` を実行。整形・Lint・型検査・Web ビルド・契約と生成型の照合が成功した。npm・pip-audit は検出0件（Linux の Python 61件、スキップ0件）。Windows 条件の colorama・tzdata は対象外。

- 標準39件成功。Web 単体9件、行88.00%（22/25、閾値70%）。API 単体21件、行89.50%（162/181、閾値80%）。Starlette の TestClient で httpx を使用することへの非推奨警告が1件。実子プロセスの実行は単体カバレッジに合算しない。
- 実 HTTP サーバー経由で PostgreSQL 統合4件と Chromium E2E 2件が成功。追加の `./scripts/test-db.sh e2e --repeat-each=2` は4件成功。
- ローカルの `./scripts/test-db.sh fault` は3件成功。定期ヘルスチェックを除いた ASGI 経由で実子プロセスと TCP リスナーまたは実 PostgreSQL を使用した。4秒の実行期限と5秒以内の応答目標を確認し、要求待機の期限処理は単体で制御して検証した。GitHub 上の定期・手動障害ワークフローは承認時点で未実行。[テスト戦略](test-strategy.md)に従って実行する。

管理者は上記の検証範囲で承認し、複数ワーカー実運転、長時間集中負荷、OS の子プロセス回収の大幅な遅延、Linux x86_64 以外の初回導入、Safari／iOS 実機、移行用5分タイムアウトの実時間発動の6項目を引き継いだ。
