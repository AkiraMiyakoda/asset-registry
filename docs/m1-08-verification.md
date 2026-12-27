# M1-08 開発環境の再現性と M1 完了条件の確認

2026-12-28、[Issue #13](https://github.com/AkiraMiyakoda/asset-registry/issues/13)。Codex による自己検証。対象は M1-07 マージ後の `5f0d5909daf38355c372d8e3c3eb61c4195c77f3`。文書更新後の CI は PR の対象 SHA ごとに確認する。[第1回独立レビュー](reviews/m1-08-summary.md)を経て、管理者が M1-08 および M1 全体の完了を承認した。

## 判定方法と環境

[仕様 v0.1.0](specification.md)第15節と[開発計画](development-plan.md)の M1-1・M1-2 を対象とする。管理者は、既存環境の設定への依存を切り分け、別の実行環境である GitHub Actions の実績と組み合わせる方式を承認した。品質基準を維持し、VM の追加整備よりポートフォリオ全体の完成を優先するため。完全な新規 OS での導入は未実施。管理者はこの制約を受容し、M1 完了を阻害しないと判断した。

- V08-01 — Ubuntu 26.04.1 x86_64、Docker Engine 29.10.2、Compose 5.8.1。GitHub から新規 clone、`git switch --detach` で上記 SHA に固定。開始時に未追跡を含む変更なし。既存の OS、共有ライブラリ、Docker デーモン、ベースレイヤーは共有し得る。
- 専用の一時領域と空の HOME、環境変数を限定したシェルを使用。npm・uv・Chromium の保存先、仮想環境、Compose プロジェクト、DB ボリューム、設定・鍵・管理者を分離。同一検証内では取得済み資産を再利用した。
- [基準 main の CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52155426737) は Ubuntu 24.04 で Web、API、契約、PostgreSQL、Chromium、依存、秘密情報の7件成功。CI にはセットアップ済みツールとキャッシュがあり、対話式の初回導入はローカルで別途確認した。

## 公開手順を使った実測

[README](../README.md)・[DB 開発手順](database-development.md)のコマンドを使用。以下は追加の確認条件と結果。

| ID | 操作・結果 |
| --- | --- |
| V08-02 | Python 3 で新しい `.env` を作成。`docker compose config --quiet`、`build --pull --no-cache`（17.27秒）、`up -d --wait`、`ps --all`。空 DB から DB・API が healthy、移行終了0、Web 起動。初回のみ既存ビルドの再利用を避けるフラグを追加。 |
| V08-03 | `docker compose run --rm --no-deps -T migrate alembic current --check-heads` と `history --verbose` で 0001 → 0002_auth (head)。Web 経由の /healthz と API 内の /readyz は正常。認証有効時の未ログイン /api/v1/auth/me は401。応答ヘッダー・本文と JSON ログの要求 ID が一致し、method、route、status、elapsed_ms を確認。API コンテナログに今回の新旧パスワードの平文一致なし。 |
| V08-04 | Chromium で API 接続成功と既定の認証利用不可表示を確認。`stop` → `up -d --no-build --wait` 後も両ヘルスチェック正常。 |
| V08-05 | OpenSSL で用途別の鍵を生成し、認証用の Compose ファイルを重ねて起動。移行 head を再確認。疑似 TTY から対話式 CLI で架空の初期管理者を作成。Playwright で実 Chromium を操作し、本人メール、ADMIN、未来の期限、パスワード変更、再認証、ログアウトを確認。同一設定で通常停止・再起動後も変更後のパスワードでログイン・ログアウト成功。ページ例外0件。 |
| V08-06 | Node.js 24.24.0 配布物を SHA-256 照合。付属 npm 11.21.3 の入替不要。uv 0.13.9 の Linux 配布物を展開。`uv python install 3.14.11` は No download found。README の Astral 20261215 配布物を SHA-256 照合して導入。`npm --prefix apps/web ci`、API の `uv sync --locked` と `./scripts/check-runtime.sh` 成功。 |
| V08-07 | Compose 停止後、DB 未設定でホストの Uvicorn と Vite を起動。/healthz と /openapi.json は200、/readyz は設計どおり503。ブラウザで接続成功と API 停止後の通信失敗表示を確認。 |
| V08-08 | Web の `npm run check`（Prettier、ESLint、tsc、Vite ビルド）、API の Ruff 検査・整形確認、mypy、`./scripts/check-contract.sh` 成功。OpenAPI と生成 TypeScript 型は正本と一致。 |

## V08-09〜11 回帰・公開成果物・回収

[品質検査](../README.md#品質検査)を実行し、API 単体も別途 `uv run --locked pytest tests/unit -q --tb=no` で確認した。実時間はコマンド単位の参考値。合算には単体と統合を含み、重複加算しない。

| 検査 | M1-07 → 今回成功 | 実時間 | 行カバレッジ |
| --- | ---: | ---: | --- |
| API 単体 | 153 → 153 | 9.89秒 | 合算で測定 |
| test-db.sh integration | 66 → 66 | 66.98秒 | 合算で測定 |
| test-db.sh coverage | 219 → 219 | 73.01秒 | 789/858、91.96%（基準80%） |
| Web test:coverage | 27 → 27 | 0.93秒 | 157/163、96.31%（基準70%） |
| test-db.sh e2e | 9 → 9 | 36.78秒 | 対象外 |

- 件数・行カバレッジは前回と一致。API 単体で Starlette TestClient と httpx の非推奨警告1件。依存変更は行わず将来の保守時に確認する。既存 Linux 上で Chromium を新規取得し、OS パッケージの追加なしで起動できた。最小 OS の前提ライブラリは未確認。
- V08-10 — `./scripts/check-dependencies.sh` は npm 検出0、Python 68レコード、スキップ0、既知の脆弱性検出なし。`./scripts/check-secrets.sh` は履歴35コミットと追跡対象の両方で検出0。API 合算・統合・E2E の整形済み JUnit は実ケース数と集計が一致、失敗・エラー・スキップ0。API XML と Web Clover の分子・分母を確認。公開用には集計のみ記載。MIT の [LICENSE](../LICENSE) と[第三者記録](third-party-licenses.md)を確認し、ロック上の npm 248組・PyPI 70組の名称と版を照合。ライセンス全文の再監査は対象外。
- V08-11 — 認証構成で対象を限定し `down --volumes --rmi local`。各試験の自動回収後に専用プロジェクトのコンテナ・イメージ・ネットワーク・ボリュームの残存なし。コンテナ名一覧は開始前と一致。ホストの使用ポート解放、clone の Git 差分なしを確認し、鍵、設定、資格情報、依存、ブラウザを含む専用一時領域を削除。共有 Docker のビルドキャッシュには一括削除を行っていない。

## 工程別の判定根拠

| 工程 | 実装と証跡 | 独立レビュー・管理者判断 | 今回の確認と残る範囲 |
| --- | --- | --- | --- |
| M1-01 | [技術選定と ADR](adr/README.md) | [0001〜0009 の承認](development-log-2026-12-23.md)。単独の独立レビュー記録は確認できず | V08-06 固定版。別 CPU は対象外 |
| M1-02 | [Web・API・契約](m1-02-review-response.md) | 第2回、12/23 承認 | V08-07・08。公開配信は後続 |
| M1-03 | [DB・移行・準備確認](m1-03-review-response.md) | 第3回、12/23 承認 | V08-02〜04。現行スキーマの巻き戻しはコード照合のみ |
| M1-04 | [品質ゲート・CI](m1-04-verification.md) | [第2回、12/24 承認](m1-04-review-response.md) | V08-08〜11。長時間負荷、複数ワーカー、Safari・iOS 実機は後続 |
| M1-05 | [認証・セッション・初期管理者](m1-05-verification.md) | 第4回、12/24 承認 | V08-05・09。本番相当 HTTPS とプロキシは後続 |
| M1-06 | [認可・本人性・トランザクション](m1-06-verification.md) | [第4回、12/28 承認](reviews/m1-06-summary.md) | V08-09。M106-05 の追加失敗注入5種類は安全上の制約により未実施・受容済み。代替実行もなし |
| M1-07 | [要求対応と総合検証](m1-07-verification.md) | [第1回、12/28 承認](reviews/m1-07-summary.md) | V08-09。期限起点の独立照合 M107-01 は Accepted・改善未実施。12時間実経過も未検証 |
| M1-08 | 本記録 V08-01〜11 | 第1回、12/28 に M1 全体とともに承認 | 新規 OS 未検証の制約を維持 |

M1-1 は NFR-007（V08-03）、008（V08-01〜07・09）、009（V08-08〜11）と AC-13 の起動部分を確認。復元演習は M5。M1-2 は FR-001・002・015、UI-001・010、NFR-001〜003・011 と AC-01 の認証導線について、V08-05 と M1-07 の要求対応・通常回帰を使用。無効アカウント・失効済みセッション・未認証・権限不足の拒否を含む。AC-02・11 は共通基盤のみ。業務別の受入は M2 以降の実装時に行う。

## 導入文書の対応表

番号は第1段階の調査記録に合わせた。認証構成の再起動は DOC-08-04 の補足として扱う。

| ID | 調査対象 | 対応・確認 |
| --- | --- | --- |
| DOC-08-01 | DB の巻き戻し | 0002_auth の拒否条件と削除対象を明記。実 DB での巻き戻しは未実施 |
| DOC-08-02 | Compose 初回設定の前提 | Python 3 と OpenSSL を明記し、設定と鍵を生成 |
| DOC-08-03 | 固定 npm・uv の導入 | 同梱 npm の版を確認し、uv の入手方法を補足 |
| DOC-08-04 | 起動確認・停止・再起動の順序 | Compose の通常構成と認証構成を確認。ホスト手順は M108-01 で補足 |
| DOC-08-05 | Chromium の実行環境 | 必要な実行環境を明記。最小 Linux の共有ライブラリは未確認 |
| DOC-08-06 | 過去と現在の検証範囲 | DB 開発手順で M1-03 当時の移行先を明記し、認証追加後の記録へ案内 |

## 人間による最終承認

2026-12-28、プロジェクト管理者は [PR #14](https://github.com/AkiraMiyakoda/asset-registry/pull/14) のレビュー対象 `1022f950acdd994a198c5609a810785a3851163c`、[必須 CI 7件の成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52157971511)、独立レビュー結果（Critical・High・Medium 各0件、Low 1件、必須修正0件）を確認し、仕様第15節に基づき M1-08 と M1 全体の完了を承認した。第2回独立レビューは不要と判断した。マージは文書更新後の必須 CI 成功と管理者の差分確認を条件とする。

M108-01 は任意の文書改善として反映した。Codex が対象 SHA の一時展開先で固定ランタイムを確認し、Uvicorn と Vite を起動。Chromium の接続成功後、修正した日英 README から各2本の curl を実行した。両言語とも /healthz と /openapi.json は HTTP 200 で、正常状態と OpenAPI 正本との JSON 一致を確認した。その後 API だけを停止し、同じ画面の再読み込みで通信失敗表示を確認した。これは限定的な自己確認であり、独立レビューによる修正後の解消確認は未実施。

### 後続工程への引継ぎ

- M2 以降は資産・貸出・管理操作、最後の ADMIN の保護、監査閲覧・CSV を各業務の実装時に検証する。AC-02・11 全体とプロジェクト全体のリリース条件は未判定。AC-13 のバックアップ・復元演習は M5 に残る。
- 業務機能とは別に、本番 HTTPS・プロキシ、複数ワーカー、長時間負荷、Safari・iOS 実機、別 CPU、最小 Linux は未検証。新規 OS 未検証の受容、M106-05 の未実施5種類、M107-01 の Accepted と改善未実施、12時間実経過の未検証を引き継ぐ。
