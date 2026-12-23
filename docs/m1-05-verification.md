# M1-05 実装と検証

- 基準 `c8ba27c`、[Issue #5](https://github.com/AkiraMiyakoda/asset-registry/issues/5)。
- 対象 FR-001、FR-002、FR-015、NFR-001〜003・007〜009・011。2026-12-24に計画と追加条件を管理者が承認した。
- [ADR-0012](adr/0012-internal-uuid.md)・[ADR-0013](adr/0013-auth-operation.md)。新規の認証APIとCookie、DB権限、運用CLIおよびブラウザの認証フローを対象とする。業務APIとリソース単位の認可は後続。

## 試験方法

| 項目 | コマンド・境界 |
| --- | --- |
| API静的検査 | `uv run --locked ruff check .`、`ruff format --check .`、`mypy app migrations scripts tests` |
| API行カバレッジ | `./scripts/test-db.sh coverage`。隔離PostgreSQLで単体・統合を同一計測に含める。API行80%ゲートを維持 |
| PostgreSQL・障害 | `./scripts/test-db.sh integration`、`./scripts/test-db.sh fault`。新規移行、巻戻しと再適用、DB停止・回復、認証競合、権限、子プロセス回収 |
| Web | `npm --prefix apps/web run check`、`npm --prefix apps/web run test:coverage`。Web行70%ゲートを維持 |
| Chromium | `./scripts/test-db.sh e2e --repeat-each=2`。実DBと実Web、別コンテキストのパスワード変更と失効、準備確認の回帰 |
| 契約・監査 | `./scripts/check-contract.sh`、`./scripts/check-dependencies.sh`、`./scripts/check-secrets.sh` |

## ハッシュ測定

初期設定（64 MiB、反復3、並列度1）を維持した。測定は Linux x86_64、Intel Core Ultra 7 270K Plus、CPU affinity 24、CPython 3.14.11、pwdlib 0.4.2とargon2-cffi 25.1.0。10回の予熱後、照合成功と誤りを混ぜて並行度ごとに計30回測った。時間は待ち時間を含む。RSSは計測用Pythonプロセスの累積ピーク。

| 並行度 | p50 | p95 | 枠不足 | ピークRSS |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 91.2 ms | 96.0 ms | 0/30 | 84.5 MiB |
| 2 | 102.1 ms | 108.1 ms | 0/30 | 148.1 MiB |
| 4 | 103.8 ms | 465.6 ms | 2/30 | 148.3 MiB |
| 8 | 102.0 ms | 263.5 ms | 6/30 | 148.3 MiB |
| 20 | 367.4 ms | 640.1 ms | 20/30 | 148.3 MiB |

単一プロセスの予備測定は `cd apps/api && uv run --locked python -m scripts.measure_argon2` で再現可能。全ワーカーのメモリ枠、実HTTP環境での長時間・複数ワーカー、未知・無効アカウントを含む時間分布、旧ハッシュの再ハッシュ性能、正式な負荷測定の100回×3セットは未検証。新規認証ストアに移行済みの旧ハッシュはないため、旧パラメーターの自動更新は定義していない。

## 運用とレビュー

アプリロールにユーザー作成と監査参照・編集・削除は付与しない。初期作成・物理整理は、管理者が単発の移行用コンテナで実行する。外部公開前に運用ロールの分離要否、信頼プロキシと送信元情報、ワーカー数・メモリ条件、HTTPS環境でのCookie送受信を独立に確認する。予定した非機能要件は [テスト戦略](test-strategy.md) と [DB運用手順](database-development.md) に従う。

本記録は自己検証。独立レビューと最終承認後に完了を判断する。

ローカルの実測ではAPI単体・統合37件（行89.03%）、Web単体16件（行86.00%）、Chromium反復6件、関連の実障害3件が成功した。固定依存の監査は既知の検出0件、Python68件のうちスキップ0件。追加の回帰とActionsの結果は対象コミットのPRで記録する。

第1回独立レビュー対象コミット `00d0a79` のGitHub ActionsではAPI単体26件・統合12件の計38件が成功した。上記のローカル37件との差の原因は未特定であり、当時の自己検証記録を保持する。修正後の結果とAPIカバレッジの測定範囲は [独立レビュー対応記録](m1-05-review-response.md) を参照する。

## 人間による最終承認

2026-12-24、プロジェクト管理者が [第4回独立レビュー](reviews/m1-05-review-04.md) を確認し、`a1a56bbbc2e4dda1d07edd8bfa3bac8f937019dc` の M1-05「ユーザーモデル・認証基盤」の完了と [PR #6](https://github.com/AkiraMiyakoda/asset-registry/pull/6) のマージを承認した。[Issue #5](https://github.com/AkiraMiyakoda/asset-registry/issues/5) の M105-01〜16 は全16件 Resolved、第4回の新規指摘は全重大度で0件。[承認対象の CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/51439774733) は必須7件成功。追加修正・第5回独立レビューは不要と判断した。文書追加後の最終先端の CI とマージ結果は PR で追跡する。

| 独立レビュー原文 | 対象 | 指摘と対応 |
| --- | --- | --- |
| [第1回](reviews/m1-05-review-01.md) | `00d0a79` | M105-01〜09。[対応記録](m1-05-review-response.md) |
| [第2回](reviews/m1-05-review-02.md) | `1178781` | M105-10〜14を追加。[対応記録](m1-05-review-02-response.md) |
| [第3回](reviews/m1-05-review-03.md) | `503854c` | M105-15・16を追加。[対応記録](m1-05-review-03-response.md) |
| [第4回](reviews/m1-05-review-04.md) | `a1a56bb` | M105-05・12・15・16の解消を確認。先に解消した12件を含め承認推奨 |

### 確定した検証結果

第4回の独立検証で API 111件（単体80件、実PostgreSQL統合31件）、Web単体23件、Chromium標準8件と3反復24件、隔離環境での実DB障害3件が成功した。成果物回帰35件は単体80件に含み、統合専用ジョブと反復を別ケースとして加算しない。行カバレッジは API 644/720（89.44%、基準80%）、Web 155/163（95.09%、基準70%）。APIの公開前後とCIの16ファイル全720行を照合し、JUnitの宣言と明細、公開XMLの許可項目、異常時の終了判定を確認した。

### 後続工程への引き継ぎ

- M1-06 は FR-002 の業務 API に対するロール・本人性・対象リソース別の認可を扱う。最新の本人状態を取得し、書き込み時は同一トランザクション内で再確認する。M1-07 で認証・認可を総合検証する。将来の無効化・再設定では認証バージョン更新と全セッション失効を同時に確定する。
- [第1回](reviews/m1-05-review-01.md) の隔離HTTPS、疑似TTY、2ワーカー、Argon2id予備測定の条件を保持する。本番相当のHTTPS終端、信頼プロキシと送信元識別、運用端末での初期管理者作成、旧ハッシュの更新、実データ保持時のダウングレード拒否は未検証。共有IPや第三者による試行枠消費は [ADR-0013](adr/0013-auth-operation.md) の残存リスク。
- Safari・iOS実機、モバイル実機と支援技術、長時間のタブ凍結、複数ワーカーの長時間負荷、正式な100回×3セットの測定、メモリ不足・資源消費・接続リークの検証を引き継ぐ。テストランナー更新時は [テスト戦略](test-strategy.md) に沿ってXML形式・丸め・公開範囲の互換性を再確認する。
