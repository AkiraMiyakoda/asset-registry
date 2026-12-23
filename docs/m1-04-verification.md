# M1-04 実装・検証記録

2026-12-24、管理者が依存候補、CI、カバレッジ閾値、成果物7日間保存、Issue・作業ブランチ・ドラフトPR、GitHub上の非公開脆弱性報告を承認した。[Issue #1](https://github.com/AkiraMiyakoda/asset-registry/issues/1)

Web・APIの品質検査とテスト、OpenAPI・生成型の再現照合、実PostgreSQLとChromium、依存・秘密情報の検査を追加した。既存の主要ランタイム・依存の固定バージョンを維持した。[第三者ライセンス確認記録](third-party-licenses.md)に追加依存を記録した。GitHub Private Vulnerability Reporting の読み戻しは `enabled: true` で、報告リンクを [SECURITY.md](../SECURITY.md) に記載した。

## ローカルの自己検証

| 検証 | 結果 |
| --- | --- |
| Web型検査・Lint・整形・ビルド | 成功 |
| Web単体 | 9成功。行88.00% |
| API型検査・Lint・整形 | 成功 |
| API単体 | 21成功。行89.50% |
| 実PostgreSQL統合 | 4成功。空DBの移行、再適用、ダウングレード、権限、トランザクション、DB停止・復旧を確認 |
| 実障害 | 3成功。正常DBへの12並行が全件200。新規接続の無応答は3.142秒、認証済み接続の一時停止は最大4.011秒。復旧後の接続回収を確認 |
| Chromium | 2成功。実WebとAPI間の通信、静的AbortSignal API無効化、API停止後の表示を確認 |
| OpenAPI・生成型 | 正規化JSONと型の再現照合に成功 |
| 依存監査 | npmとpip-auditで既知の検出0件。Python 61件、スキップ0件。Windows 条件の colorama・tzdata は Linux 同期環境に導入されないため、この検査の対象外 |

親と子の計測範囲、障害試験を追加で実行する条件は [テスト戦略](test-strategy.md) を参照する。Gitleaks は全到達履歴・PR差分・追跡ファイルの3範囲を対象とし、検出値をマスクする。pip-audit の検査不能依存は対象と理由を表示して失敗させる。テスト資格情報は一時生成し、GitHubログをマスクし、統合・障害のJUnitからもマスクする。キャッシュは公開依存のダウンロード内容を対象とし、資格情報ファイルはキャッシュ・成果物に含めない。

## 独立レビューで確認する事項

検証用Composeだけが動的なループバックポートでPostgreSQLとAPIを公開する。通常の開発構成のポートは変更していない。実障害の5秒は観測したLinux環境での運用目標。複数ワーカー、長時間負荷、OSの回収遅延、Linux x86_64以外の初回導入、Safari/iOS実機、Compose v2でのビルド、移行用5分タイムアウトの実時間試験は引き続き未検証とする。

この記録はローカル自己検証を示す。GitHub Actions の結果はPRの対象コミットのチェックを参照する。独立レビューと人間の最終承認後に完了とする。
