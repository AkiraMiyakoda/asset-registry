# Asset Registry アーキテクチャ

**状態 ADR-0001〜0023 採択済み、[M1-01〜08 を含む M1 全体が完了](m1-08-verification.md#人間による最終承認)（2026-12-28 人間承認）**。根拠は承認済みの[仕様書 v0.1.0](specification.md)。図は全体設計を示す。[公開 API](openapi.json) は認証・ヘルスチェックに加え、資産の一覧・検索・詳細・登録・編集と集計を実装済み。2026-12-28 に管理者が [M2-02 の完了](m2-02-verification.md#人間による最終承認)を承認した。同日に [M2-03 の完了](m2-03-verification.md#人間による最終承認)を承認した。[M2-04](m2-04-verification.md) ではログイン後の既定をダッシュボードに変更し、総数と状態別件数から一覧に遷移できる。管理者は [M2-04 と M2 全体の完了](m2-04-verification.md#人間による最終承認)を承認した。

2026-12-30 に管理者が [M3-02 の完了](m3-02-verification.md#人間による最終承認)を承認した。貸出・返却、メンテナンス開始・終了、除籍、貸出履歴、管理者専用の貸出先候補取得の API を実装し、資産詳細 API に権限に応じた現在の貸出情報を追加した。[M3-03](m3-03-verification.md) で貸出・返却・状態変更・貸出履歴の画面を実装した。2026-12-30 に管理者が[独立レビュー2回](reviews/m3-03-summary.md)を経て[M3-03の完了](m3-03-verification.md#人間による最終承認)を承認した。ユーザー管理、監査閲覧、CSV は未実装。Compose による起動と DB 管理は [DB 開発手順](database-development.md) を参照する。

2026-12-30 に管理者が[M3-04 と M3-1 の完了](m3-04-verification.md#人間による最終承認)を承認した。6遷移で貸出・資産・監査と集計を照合した。操作の識別には要求IDと資産の版を用いる。異なる書込み間で時刻の一意性・単調増加は保証しない。

## システム構成

単一組織向けのモジュール化モノリスを一つのリポジトリで管理する。Web と API は個別にビルドし、デモでは一つの HTTPS オリジンで配信する。ローカルでは Vite が API のリクエストを転送する。

```mermaid
flowchart LR
    Browser["ブラウザ"]
    Entry["HTTPS 入口 / ローカル Vite"]
    Web["React 静的 UI"]
    API["FastAPI /api/v1"]
    DB[("PostgreSQL")]
    Migrate["Alembic 移行ジョブ"]
    Browser -->|"同一オリジン"| Entry
    Entry -->|"画面・静的資産"| Web
    Entry -->|"JSON / CSV"| API
    API -->|"内部接続・アプリロール"| DB
    Migrate -->|"内部接続・移行ロール"| DB
```

| コンポーネント | 責務と依存 |
| --- | --- |
| Web | 日本語 UI、入力補助、画面状態、権限別表示。型付きクライアントを通して API を呼び出す |
| API の HTTP 層 | 入力・出力の検証、セッション・CSRF の検証、エラー変換、request_id の付与。ユースケースを呼ぶ |
| ユースケース | 現在ロール・本人性・対象の判断、状態遷移、トランザクション管理、監査の記録。永続化モジュールを利用する |
| 永続化 | クエリ、ORM モデル、制約、ロック。同期 SQLAlchemy 接続 を通じ PostgreSQL に接続する |
| 移行 | Alembic でスキーマを管理する。実行環境の依存順序は [ADR-0009](adr/0009-containers-environments.md) で扱う |

エラー形式とステータスは仕様第7節に従い、共通ハンドラーが API 応答を組み立てる。HTTP ステータス、処理時間と request_id を記録し、機密値の扱いは[セキュリティ方針](../SECURITY.md)に従う。Web は契約から生成した型を使って通信し、[ADR-0006](adr/0006-api-contract.md) の CI 照合で変更を検出する。

## 認証・認可と書き込み

```mermaid
sequenceDiagram
    participant W as ブラウザ
    participant A as API
    participant P as PostgreSQL
    W->>A: ログイン（同一オリジン）
    A->>P: 試行制限とユーザーを確認
    A->>A: パスワードを検証
    A->>P: 新しいセッションを保存
    A-->>W: セッション Cookie
    W->>A: 認証済みの CSRF トークン取得
    W->>A: 書き込み、Cookie と CSRF ヘッダー
    A->>P: セッションとユーザー状態を確認
    A->>A: CSRF・ロール・本人性・対象を検証
    A->>P: 許可された更新と監査を単一の tx で実行
    A-->>W: 結果と request_id
```

セッション方式、Cookie、失効、試行上限の設計は [ADR-0007](adr/0007-authentication-authorization.md) を参照する。変更と競合し得るユーザー状態・対象状態は書き込みトランザクション内で保護した上で再確認する。書き込みは一ユースケースにつき一回のコミットとし、資産状態・業務履歴・監査をまとめる。ロック・制約・移行の方針は [ADR-0004](adr/0004-database-persistence.md) に従う。

## M2 の設計と現在の境界

2026-12-28 に管理者が [M2-01 の設計完了](m2-01-design.md#人間による最終承認)を承認し、ADR-0015・0016 を採択した。[M2-02](m2-02-verification.md) で DB head を `0003_assets` に進め、資産4操作と認証応答の session_epoch を追加した。

- Web は React のハッシュ遷移と既存の型付きクライアントを使い、認証 API から取得した非秘密の session_epoch と履歴が一致した場合のみ検索条件を復元する。本人・セッション切替時は保護画面と旧通信結果を破棄する。認証操作と同じ Web Lock 内で本人情報・CSRF・本人情報の順に確認し、業務要求を開始する。応答待ちの間はロックを解放し、表示対象・画面の世代・要求ごとのコントローラーで応答を選別する。
- API は許可項目を検証し、資産ユースケースが既存 Permission と同一接続で対象確認・版判定・変更・追加専用監査を行う。全状態で ADMIN が基本情報を訂正できる。貸出・メンテナンス中は終了用に1版を残す。所有者を仮定せず、認証サービス内部に保持する初回の内部セッション ID と Principal を待機後と監査を含む確定直前に再照合する。Web 用の session_epoch は判定に使わない。
- M2-02 で Docker とホストの API 起動に `--no-access-log` を徹底し、クエリを含まない既存の構造化ログを維持する。
- 永続化層は SQLAlchemy Core と PostgreSQL の制約を使う。一覧の件数と明細は単一 SQL、GET /api/v1/dashboard は DASHBOARD 権限で読み取り、全件と除籍を含む4状態の件数を単一 SQL で取得する。別要求の一覧とはスナップショットを共有しない。検索条件は M4 の全件出力と共有する。

## 環境

| 環境 | 構成 |
| --- | --- |
| ローカル | Linux と Compose。内部 API・DB、一回限りの移行、名前付きボリュームを利用 |
| CI | GitHub Actions。バージョン固定、実 PostgreSQL、用途別の使い捨て DB で品質ゲートを実行 |
| デモ | HTTPS の入口、Web 静的配信、API、専用 DB。仕様の隔離条件を満たすまで読み取り専用を提案 |

設定は API 起動時に検証し、公開可能な Web 設定だけをビルドに渡す。環境分離、秘密情報、ヘルスチェック、移行タイミング、復旧は [ADR-0009](adr/0009-containers-environments.md) を参照する。

## 予定ディレクトリ

```text
asset-registry/
├── .node-version
├── .env.example
├── compose.yaml
├── .github/workflows/
├── apps/
│   ├── web/
│   │   ├── package.json
│   │   ├── package-lock.json
│   │   ├── e2e/                    # Chromium 試験
│   │   └── src/
│   │       ├── app/                 # ルーティングと画面構成
│   │       ├── features/            # 認証・資産・貸出などの画面とテスト
│   │       ├── components/          # 共有 UI
│   │       └── api/                 # 型付き通信、generated/ に契約由来の型
│   └── api/
│       ├── .python-version
│       ├── pyproject.toml
│       ├── uv.lock
│       ├── migrations/
│       ├── tests/
│       └── app/
│           ├── api/                 # ルーター・入出力モデル・エラー変換
│           ├── services/            # 業務ユースケースとトランザクション境界
│           ├── auth/                # セッション・認可の共通処理
│           ├── persistence/         # ORM・クエリ・接続
│           └── settings.py
├── docs/
│   ├── specification.md
│   ├── architecture.md
│   ├── openapi.json
│   └── adr/
├── tests/                         # 隔離試験用 Compose 設定
└── infra/
```

## 関連 ADR

ADR-0001〜0023 は採択済み。[採択済み ADR の一覧](adr/README.md#採択済み-adr)を参照する。

| ADR | 判断 |
| --- | --- |
| [0001](adr/0001-application-architecture.md) | モノレポとコンポーネントの責務 |
| [0002](adr/0002-frontend-stack.md) | Node.js・TypeScript・React・Vite |
| [0003](adr/0003-backend-stack.md) | Python・FastAPI・同期 API |
| [0004](adr/0004-database-persistence.md) | PostgreSQL・ORM・移行・整合性 |
| [0005](adr/0005-package-management.md) | npm・uv・バージョン固定 |
| [0006](adr/0006-api-contract.md) | API 契約・型生成 |
| [0007](adr/0007-authentication-authorization.md) | 認証・認可・セッション |
| [0008](adr/0008-testing-code-quality.md) | テスト・静的解析・品質ゲート |
| [0009](adr/0009-containers-environments.md) | コンテナ・CI・デモ構成 |
| [0010](adr/0010-project-license.md) | 本体の MIT License |
| [0011](adr/0011-readiness-probe.md) | 準備確認の実行分離と結果共有 |
| [0012](adr/0012-internal-uuid.md) | 内部IDにUUIDv4を採用 |
| [0013](adr/0013-auth-operation.md) | 認証の運用値とトランザクション境界 |
| [0014](adr/0014-authorization.md) | ロール・本人性・対象リソースによる認可 |
| [0015](adr/0015-asset-model.md) | 資産の識別・保存・編集競合 |
| [0016](adr/0016-asset-api-audit.md) | 資産 API の一貫性・権限と業務監査 |
| [0017](adr/0017-loan-model.md) | 貸出データモデル・状態整合性・版・DB権限 |
| [0018](adr/0018-loan-transactions.md) | 複数ユーザー取引・ロック順序・失効と再確認 |
| [0019](adr/0019-loan-api-audit.md) | 貸出API・情報開示・業務監査 |
| [0020](adr/0020-user-edit-token.md) | ユーザーの編集競合・移行・列権限 |
| [0021](adr/0021-admin-lock.md) | 通常利用可能なADMINの維持と管理取引 |
| [0022](adr/0022-temporary-credentials.md) | 仮資格・認証版の終端と全端末失効 |
| [0023](adr/0023-user-api-audit.md) | 管理API・権限・開示と業務監査 |

## 過去のレビューと承認記録

- **M1-02 承認済み** — 固定ランタイムとロックファイル、Web・API の最小構成、同一オリジンの疎通、`/healthz`、[OpenAPI 契約](openapi.json)。Linux x86_64 でクリーンインストール、起動、型検査・ビルド、Chrome での疎通を検証した。[レビュー対応記録](m1-02-review-response.md)に検証条件、承認、残課題を記載する。
- **M1-03 完了** — ローカル Compose で `db` の準備完了後に `migrate` を実行し、API と Web を起動する。内部の `/readyz` は業務用プールと分離した子プロセスで DB とリビジョンを確認する。同一ワーカーの要求でプローブ結果を共有する方式は [ADR-0011](adr/0011-readiness-probe.md) に従う。移行接続は専用の実行・ロック待ち期限を持つ。[DB 開発手順](database-development.md) と[レビュー対応記録](m1-03-review-response.md)を参照する。
- M1-01 の証跡は Codex による公式資料・公開パッケージメタデータの調査、比較案、文書整備。人間の承認は各 ADR と[開発計画](development-plan.md)に記録した。

- **[M1-04 完了](m1-04-review-response.md#第2回独立レビューと最終承認)** — OpenAPI 正本から Web 型を生成する。CI の `API contract` は FastAPI の正規化出力を正本と、再生成した TypeScript 型を追跡済みの型と照合する。Web と API の単体・実 PostgreSQL・Chromium は [テスト戦略](test-strategy.md) に従う。

## 現在の実装と保留事項

[M1-07 の総合検証](m1-07-verification.md#人間による最終承認)では、認証 API と共通認可基盤を実 PostgreSQL で検証し、ADMIN・MEMBER の本人パスワード変更を Chromium で確認した。未実装の業務 API の受入は各機能で行う。

M1-05 は認証を `app/api/auth.py`、トランザクションと資格情報を `app/auth/` に分ける。永続データはユーザー、セッション、試行制限、監査の4表に保存する。パスワード照合中はDBを保持せず、書き込み時の再認証と試行枠の境界は [ADR-0013](adr/0013-auth-operation.md) に従う。

ログイン制限値と初期管理者の初回変更方針はADR-0013で採択済み。一般ユーザーへの初回変更強制、再設定時の資格情報の受け渡し、再有効化の契約はM3で確認する。デモのホスティング・費用・運用条件と公開時の /readyz の扱いは[開発計画](development-plan.md)に沿って確定する。

### M1-06 認可の適用手順

[認可基盤の最終承認](m1-06-verification.md#人間による最終承認)は共通の権限判定と既存の本人パスワード変更への適用を対象とする。業務 API ごとの認可と応答項目の制御は各機能の実装時に検証する。

[ADR-0014](adr/0014-authorization.md) の対象は保護API。共通HTTP境界とJSON検証だけでは認可されない。認証APIは既存の個別要件を保つ。新しい業務ルートでは次を満たす。

- 保護読み取りは `app/api/common.py` の `authorized_read(request, permission)` 内で実行する。本人行を FOR SHARE で保護して再認証し、同じ接続で対象・本人条件・応答を確定する。履歴は history_owner の条件を件数・明細で共有し、一つのSQL文で同じスナップショットを参照する。個別履歴は対象の借主で判定し、応答項目は許可リストに絞る。
- 失効・降格・無効化の確定が先なら旧権限を拒否する。読み取りが先なら応答確定まで変更が待つ。終了時の期限再検証を通った応答は後続の失効で取り消さない。結果をメモリーに確定し、接続解放後に送信する。遅延クエリや本人情報だけの持ち出しを避ける。
- 単一ユーザーの書き込みは `authorized_write` でOriginを確認し、サービスが開くトランザクション内で再認証・CSRF・権限を確認する。対象の所有者は `owner_under_lock` で同じ接続から取得する。所有者取得後も期限等を再確認する。許可後の更新と監査は渡された接続を使い、失敗時は例外を外まで伝播させる。
- 複数ユーザーの更新は単一ユーザー用の処理を先に呼ばず、ADR-0014の順序で `lock_users` を使ってから `require(write=True)` と認可を行う。ロール変更は全端末の失効を伴う。
- バージョン付きJSON書き込みの上限は認証で8192バイト、業務用は実受信65,536バイト。CSV の処理は M4 で分離する。
- Webは生成型の `Identity.user.role` を表示制御に使う。認証情報を本人や権限の証明としてクライアントから申告させない。業務画面は後続工程で扱う。

## M3-1 の設計境界

2026-12-30、管理者は[M3-01設計](m3-01-design.md#人間による最終承認)の完了を承認した。ADR-0015の補足を承認し、以下の3件を採択した。同日、管理者は貸出DB・API・監査の[M3-02完了を承認](m3-02-verification.md#人間による最終承認)した。貸出・資産・監査の書込みは単一業務取引で確定する。[試験台帳の保証範囲](reviews/m3-02-summary.md#受容条件と再評価)は現行の取引構成と試験ごとのエンジン破棄を前提とする。画面の実装は M3-03 が対象。

[貸出画面](../apps/web/src/features/assets/Loans.tsx)は既存の資産詳細と認証世代を共有する。詳細・履歴・候補・状態書込みは別々の useRequest を使う。各要求の開始を認証変更と Web Locks で直列化し、画面終了時は世代ごとに破棄する。履歴のハッシュには page と page_size のみを許す。候補検索語と選択はコンポーネント内で保持する。書込みの後は詳細を再取得し、確認画面を作り直す。貸出・返却の結果不明時は権限内の履歴も取得する。現在の状態から要求の成否を推定せず、書込みを自動再送しない。

- [0017](adr/0017-loan-model.md)でassetsの更新列にstatusを限定追加する。DBは有効貸出の部分一意、業務サービスは6遷移、状態と履歴の対応、終了用の版予約を担う。直接SQLには業務規則全体の保証がない。
- [0018](adr/0018-loan-transactions.md)で複数人をUUID順に保護してから資産・貸出を保護する。本人先行の単一人処理と区別し、更新・監査・最終再確認を同一接続で完結する。
- [0019](adr/0019-loan-api-audit.md)で候補をADMINに限定し、本人条件を集計前に適用する。表示名は現在値。Reactの既存ハッシュ遷移・セッション照合を継承し、不明な書込結果は再照会する。[検証計画](test-strategy.md#m3-1-の検証計画)で保証境界を確認する。

## ユーザー管理の採択済み設計

[設計承認](m3-05-design.md#人間による最終承認)の対象は管理APIと画面の設計まで。ADR-0013で初期管理者作成をCLIに限定した経緯を保持する。M3-06では管理登録のため、asset_app の users への INSERT をADR-0020と設計書§4の列に限って認める。表全体の更新や物理削除は許可しない。現行DB権限は未変更。
