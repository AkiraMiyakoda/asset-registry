# Asset Registry

日本語（正本） · [English](README.en.md) · [起動手順](#起動と開発) · [レビュー結果](docs/reviews/m2-02-summary.md)

Asset Registry は、架空の小規模企業の備品を管理する Web アプリケーションと REST API です。要求分析から設計、実装、テスト、独立レビューまでの各工程で、AI 駆動開発をどのように実践したかを記録することを目的としています。

人間のプロジェクト管理者が要求と設計を承認し、リスクの受容、開発工程の完了、マージの可否を判断します。Codex は設計案の比較、承認範囲内の実装とテスト、検証結果の記録を担当します。独立レビューは、実装とは別の Codex セッションで行います。

## 開発状況と品質実績

**2026年12月30日、管理者は[独立レビュー2回](docs/reviews/m3-04-summary.md)を経て[M3-04 と M3-1 の完了を承認](docs/m3-04-verification.md#人間による最終承認)しました。** [PR #32](https://github.com/AkiraMiyakoda/asset-registry/pull/32) で貸出・返却、メンテナンス開始・終了、除籍、権限別貸出履歴の画面を実装しました。

[M2](docs/reviews/m2-04-summary.md) までに認証、資産管理、検索、ダッシュボードの画面と API を実装しました。[M3-02](docs/reviews/m3-02-summary.md) の貸出 API と M3-03 の画面を含む通常回帰の実績を示します。

| [M3-05 設計完了承認時点](docs/m3-05-design.md#人間による最終承認)の指標 | 実績 |
| --- | ---: |
| [採択済みの設計判断記録（ADR）](docs/adr/README.md) | 23件 |
| API 単体 / PostgreSQL 統合 / 合算 | 205件 / 182件 / 387件 |
| Web 単体 / Chromium E2E | 121件 / 35件 |
| **重複を除いた成功件数** | **543件** |
| API 行カバレッジ | 95.10%（1,224/1,287行） |
| Web 行カバレッジ | 92.91%（603/649行） |
| [承認対象の必須 CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52764950535) | 7/7 成功 |
| 失敗 / エラー / スキップ | 0 / 0 / 0 |

## AI 駆動開発のプロセス

備品管理の業務を整理し、誰が何を操作できるかを機能要求に、性能や安全性を非機能要求に分けて、受入基準とともに[仕様書 v0.1.0](docs/specification.md) にまとめました。

```mermaid
flowchart TD
    A["人間と AI が要求を整理し、AI が選択肢を比較"] --> B["人間が仕様・設計判断・受入条件を承認"]
    B --> C["実装担当 AI がコードとテストを作成し、自己検証"]
    C --> D["別セッションの AI が仕様・差分・実測を独立レビュー"]
    D --> E{"人間が指摘とリスクを評価"}
    E -->|修正が必要| F["実装担当 AI が再現・修正・再検証"]
    F --> D
    E -->|残存リスクを受容| G["人間が完了とマージを承認"]
    G --> H["最終コミットの必須 CI 成功を確認してマージ"]
```

## 人間と AI の役割分担

- **プロジェクト管理者**は要求の優先順位と受入基準を決め、レビュー指摘を評価して追加修正の要否を判断します。
- **実装担当の Codex** は技術的な選択肢を比較し、コードと自動テストを作成して、検証結果と制約を記録します。
- **独立レビュー担当の Codex** は対象コミットを固定し、仕様への適合性を確認して、独立した実測値と実装担当の報告を照合します。

## 技術的な設計判断・課題解決事例

### 資産編集と競合試験

FR-006「資産詳細・編集」では、古い版に基づく更新を API で拒否する[設計](docs/m2-01-design.md)を採用しました。[Issue #17](https://github.com/AkiraMiyakoda/asset-registry/issues/17) に受入条件を、[PR #18](https://github.com/AkiraMiyakoda/asset-registry/pull/18) に実装、試験、修正、最終承認の経緯を記録しています。

[修正前の試験](docs/m2-02-verification.md#初回実装時の記録と再確認)は [CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52169041974) に合格しましたが、[独立レビュー](docs/reviews/m2-02-summary.md)で、無関係な PostgreSQL 接続の待機でも判定条件を満たすことが分かりました。修正後は操作ごとに両接続のバックエンドプロセス ID を取得し、先行接続が後続接続を待機させていることを確認してから先行処理を再開します。

### 設計とレビューでの判断

- [資産設計のレビュー](docs/reviews/m2-01-summary.md)では、管理者が必須2件と任意2件の全件対応を選び、第2回レビュー後に [ADR-0015・0016 を採択](docs/m2-01-design.md#人間による最終承認)しました。
- M2-02 では、実装担当が第1回の指摘4件を[修正・再検証](docs/m2-02-review-01-response.md)し、第2回独立レビューで全件の解消を確認しました。管理者は[追加修正と第3回レビューは不要と判断](docs/m2-02-verification.md#人間による最終承認)しました。
- [M2-03 の第2回独立レビュー](docs/reviews/m2-03-summary.md)で4件すべての解消を確認し、管理者は追加修正・第3回レビューを不要と判断して[完了を承認](docs/m2-03-verification.md#人間による最終承認)しました。
- [DB 障害時の準備確認に関する設計比較](docs/adr/0011-readiness-probe.md)には、検討した代替案と採用しなかった理由を記録しています。

### 10,000資産での SQL 性能予備検証

想定規模の10,000資産で `EXPLAIN ANALYZE` により実行計画を確認し、7条件の[中央値・p95・最大値](docs/m2-04-performance.md)を記録しました。集計 SQL の p95 は0.703 ms でした。独立レビュアーが別セッションで再測定しました。現段階では索引の追加と集計専用テーブルの導入を見送りました。本番相当の API 性能評価は M5 で実施します。

### 設計と検証結果

| 課題 | 採択した設計 | 検証結果と証跡 |
| --- | --- | --- |
| DB が応答せず、準備確認の処理が残る | [子プロセスで DB 接続を分離](docs/adr/0011-readiness-probe.md)。1ワーカーで最大16要求が実行中の結果を共有 | [実障害試験](docs/development-log-2026-12-23.md)で正常時は12並行すべて200。接続後の無応答では12件が最大4.136秒で503、復旧後は200 |
| 読み取り中に利用者が降格し、古い権限でデータを取得できる | [共有ロック取得後に再認証](docs/adr/0014-authorization.md)。応答値の確定と終了時の再確認まで同じトランザクションで処理 | [隔離ルートの競合試験](docs/m1-06-review-response.md)で降格が先なら401。読み取りが先なら降格が待機し、次の要求が401 |
| 管理番号の二重登録と古い版による上書き | [正規化後の一意制約、行ロックと版照合](docs/adr/0015-asset-model.md)を併用 | [実 DB の待機を確認](docs/reviews/m2-02-summary.md)。登録は201と409、編集は200と409。資産は1件、版は2 |
| 監査の書き込みに失敗して資産変更だけが残る | [資産変更と監査追加を同一トランザクションにまとめる](docs/adr/0016-asset-api-audit.md) | [監査処理で DB エラーを起こす試験](apps/api/tests/integration/test_assets.py)で503を確認。登録・編集とも資産と監査は変更前のまま |
| 試験終了時、所有確認前に一部のデータが削除される | 専用の隔離 DB で[6表を保護](docs/m3-02-verification.md)し、所有確認後に単一取引で原子的に回収 | [M2の回収試験](docs/m2-02-review-01-response.md)で所有不一致時は削除0回。削除後の例外でも5表すべてが回収直前と一致。[M3-02の独立レビュー](docs/reviews/m3-02-summary.md)では用途別に UUID を管理し、操作・監査台帳を双方向に照合。実 PostgreSQL で通常・最適化 Python とも各68件成功。追加の所有不一致44件は各実行で変更 SQL 発行0件、6表不変 |
| API と Web の型が別々に変わる | [OpenAPI を正本](docs/adr/0006-api-contract.md)とし、FastAPI の出力と TypeScript 生成型を[差分検査](scripts/check-contract.sh) | [M2-02 マージ後の API contract](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52173897691) で両方とも差分なし |
| サーバーで確定後、ブラウザに成功応答が届かない | [結果不明と失敗確定を区別](docs/m3-03-verification.md#応答消失の保証範囲)し、自動再送を禁止。確認世代ごとに詳細と貸出履歴を再取得 | [独立試験](docs/reviews/m3-03-summary.md#第2回)で貸出・返却の上流 HTTP 200 確認後に配送を遮断。各 POST・成功監査は各1件、自動再送0回。旧応答は表示せず、履歴は返却済み。上流応答自体の消失、実ネットワーク障害全般、永続的障害復旧は保証外 |
| 6遷移で各層の記録は一致するか | [独立検証](docs/reviews/m3-04-summary.md)の各シナリオで5資産を用意し、1資産だけを操作。2シナリオで6種類の遷移・7操作・9時点を検証し、両ロールで一覧90組を照合 | 状態・版・履歴・監査・ダッシュボードが一致。残り4資産と関連する貸出・監査は不変。待機17件で物理接続PIDと実ブロッカーを照合 |
| 試験が時刻の一意性・単調増加を仮定 | 525件成功後のレビューで発見。製品・設計を維持し、操作台帳と要求ID・版で照合 | 合成時刻5条件で同時刻・逆転を含めて検証。他人の貸出日時・UUID順4条件で非開示を確認。監査・履歴・日時の不一致を検出。実時計の後退は未検証 |
| 公開JUnitを匿名のまま失敗箇所を調べる | 明示指定した管理者専用領域に許可項目のみ保存。権限0700/0600、上書き防止、シンボリックリンク拒否 | 初回のcase-19をログイン入力段階まで特定。根本原因は未確定 |

## アーキテクチャと技術スタック

単一組織向けの[モジュール化モノリス](docs/architecture.md)です。Web と API は個別にビルドし、ローカルでは Docker Compose で構成します。

- **Web** — React、TypeScript、Vite。開発時は Vite が同一オリジンの API 要求を転送します。
- **API** — Python、FastAPI、SQLAlchemy Core。API 側でロールと操作権限を検査します。
- **DB** — PostgreSQL 18、Alembic。移行用と通常 API 用のロールを分け、[通常ロールの更新権限を列単位で制限](docs/database-development.md)します。

## 実装済み機能とロードマップ

[開発計画](docs/development-plan.md)のうち、[M1](docs/m1-08-verification.md#人間による最終承認)、[M2](docs/m2-04-verification.md#人間による最終承認)、[M3-1](docs/m3-04-verification.md#人間による最終承認) は完了承認済みです。M3 全体は未完了です。

- **認証画面・API** — 日本語画面で API 疎通、ログイン、本人のメールアドレスとセッション期限、パスワード変更、ログアウトを確認できます。初期管理者は対話式 CLI で作成し、認証イベントは監査ログに記録します。
- **資産管理 API** — 認証時に ADMIN と MEMBER が[一覧・検索・詳細・状態別集計](docs/openapi.json)を利用できます。登録と基本情報の訂正は ADMIN 専用です。書き込みには同一オリジンと CSRF トークンが必要です。編集時は取得した `version` を指定し、競合時は再取得してください。
- **資産管理画面** — ログイン後はダッシュボードが開きます。総数から[資産一覧](docs/images/m2-03-assets.png)へ、状態別件数から絞り込んだ一覧へ移動できます。管理番号または資産名から[詳細](docs/images/m2-03-detail.png)へ移動できます。ADMIN は登録と編集が可能です。競合時は最新値を取得し、比較してから再編集します。本人情報とパスワード変更は「アカウント」にあります。
- **貸出・状態管理 API（M3-02）** — 貸出・返却、メンテナンス開始・終了、除籍、貸出履歴、管理者専用の貸出先候補取得を実装しました。
- **貸出・状態管理画面（M3-03）** — 資産詳細から権限と状態に応じて操作できます。管理者は貸出先の本人が「アカウント」で確認した UUID と照合し、確認できないときは中止します。「貸出履歴」では管理者は全員分、一般利用者は本人分を確認できます。競合時は最新情報を取得し、結果不明の操作は自動再送しません。
- **今後の計画** — 2026年12月30日、管理者は[2回のレビュー](docs/reviews/m3-05-summary.md)を経て[M3-05 ユーザー管理の設計完了](docs/m3-05-design.md#人間による最終承認)を承認しました。API（M3-06）と画面（M3-07）は未実装で、M3-2 は未完了です。M4 は監査閲覧と CSV 入出力、M5 は本番相当の性能とバックアップ復元の検証です。公開デモも今後の予定です。

<details>
<summary>資産管理画面（架空の試験データ）</summary>

画面例はそれぞれ別の試験で撮影したため、資産件数が異なります。

![ダッシュボード](docs/images/m2-04-dashboard.png)

![資産一覧と絞り込み](docs/images/m2-03-assets.png)

![資産詳細](docs/images/m2-03-detail.png)

![架空の利用者のUUIDを照合する貸出確認](docs/images/m3-03-confirm.png)

![管理者の貸出履歴](docs/images/m3-03-loans.png)

</details>

## テスト戦略と品質ゲート

[テスト戦略](docs/test-strategy.md)では、pytest と Vitest で入力境界、実 PostgreSQL で制約・競合・ロールバック、Playwright と Chromium で[認証画面の操作](docs/m1-07-verification.md)と[資産画面](docs/m2-03-verification.md)を検証します。API 合算387件に PostgreSQL 統合182件を含みます。543件は M2 比166件増、M3-03 比22件増です。再実行、最適化実行、独立追加検証、性能測定は加算していません。

必須7項目は Web quality、API quality、PostgreSQL integration、Chromium E2E、API contract、Dependency audit、Secret scan です。行カバレッジの下限は API 80%、Web 70%。件数と行カバレッジだけでは、競合が実際に起きたか、期待値が正しいかは判断できません。

## 未検証事項と残存リスク

管理者は品質基準と必須 CI を維持し、追加検証の効果とポートフォリオ全体の完成を考慮して、次の制約を受容しました。

- **[M106-05](docs/reviews/m1-06-summary.md)（[管理者の判断](docs/m1-06-verification.md#人間による最終承認)）** — 通常の回帰試験とコード確認で解消と判定。AI ツールの安全制限により追加の失敗注入5種類は未実施で、各条件で期限切れ試験が異常を検出できるかは未確認です。
- **[M107-01](docs/reviews/m1-07-summary.md)** — 記録上の有効期間12時間と本人情報参照後の非延長を確認。12時間の実経過と、作成時刻がログイン前後の DB 時刻の間にあるかは未検証です。後者は Low、Accepted、改善未実施です。
- **[環境と運用](docs/m1-08-verification.md)** — 既存 Linux の隔離 clone と GitHub Actions で検証しました。新規 OS、最小 Linux の共有ライブラリ、本番相当の HTTPS・複数ワーカー・長時間負荷、Safari・iOS 実機は未検証です。
- **[資産 API の境界](docs/m2-02-verification.md#境界と引継ぎ)** — 最終のセッション検査からコミットまでに時間が経過します。検索の件数と明細は同一 SQL で取得しますが、ページをまたいだ結果の固定は保証しません。
- **[資産画面の検証](docs/m2-03-verification.md#受容した制約と引継ぎ)** — BFCache 復帰イベント、503、通信断は模擬しました。実際のキャッシュ復元、支援技術、全面的なアクセシビリティ監査は未確認です。
- **[ダッシュボード](docs/m2-04-verification.md)** — 集計と一覧の要求の間に更新があると件数が変わり得ます。状態遷移後の API 集計を M3-02 で確認し、M3-03 では画面で状態別件数と一覧を照合しました。[M3-04 の総合検証](docs/m3-04-verification.md)では、両ロールで6種類の遷移を画面・API・DB間で照合しました。

## 起動と開発

API との接続確認までなら既定の Compose 構成で起動できます。資産画面・API を利用する場合は「認証を試す」まで進んでください。

### Docker Compose で起動

Docker Engine と Compose に加え、初回の設定ファイル作成には `python3`、認証鍵の生成には `openssl` を使います。

ローカル構成は Vite、FastAPI、PostgreSQL 18、一回実行の Alembic 移行ジョブです。[DB 開発手順](docs/database-development.md)に沿って追跡対象外の `.env` に3種類のローカルパスワードを用意してから、次を実行します。

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps --all
```

Web は既定でループバックの 5173 ポートに公開します。ポートが競合する場合は `.env` で `WEB_PORT` を変更してください。停止後も PostgreSQL のボリュームは保持されます。DB ロール、準備状態、移行、復旧は開発手順を参照してください。

起動中に [Web 画面](http://127.0.0.1:5173) で API 接続を確認します。ポートを変更した場合は URL と認証用の `AUTH_ORIGIN` にも反映してください。確認後は `docker compose stop` で停止し、同じ構成を `docker compose up -d --no-build --wait` で再起動できます。

#### 認証を試す

既定の Compose 構成では DB 移行を実行しますが、認証は無効です。API への接続に成功すると、認証欄に認証を利用できない旨が表示されます。

[認証を有効にする手順](docs/database-development.md#認証を有効にする)に沿って、3種類の鍵と Web の許可オリジンを設定し、`compose.auth.yaml` を追加して起動します。DB 移行 `0004_loans` の適用を確認し、CLI で初期管理者を作成してください。Web Locks 対応ブラウザで、HTTPS または `http://127.0.0.1:5173` などの安全とみなされるループバックアドレスを使います。

<details>
<summary>ホストで開発する場合の手順（固定ランタイム・起動・ビルド・契約照合）</summary>

検索語をアクセスログに残さないため、ホスト起動でも `--no-access-log` を維持してください。

### コンテナを使わないローカル開発

Web と API を単独で起動する手順です。DB 設定がない場合も `/healthz` は利用でき、`/readyz` は準備未完了を返します。

Node.js **24.24.0**、npm **11.21.3**、CPython **3.14.11**、uv **0.13.9** を使用します。Node.js は `.node-version`、Python は `apps/api/.python-version` で固定しています。

`.node-version` は必要なバージョンを示すファイルです。`npm ci` の前に、使用する端末でバージョン管理ツールから Node.js 24.24.0 を選ぶか、展開した Node.js 24.24.0 の `bin` を PATH の先頭に追加します。パスは実際の展開先に置き換えてください。

```sh
export PATH="/path/to/node-v24.24.0/bin:$PATH"
node --version  # v24.24.0
npm --version   # 11.21.3
```

`EBADENGINE` が出た場合は、エラーの `Actual` と上のバージョンを照合します。Web を別の端末で起動する場合は、その端末でも同じバージョンを選択します。

#### Python の導入

Linux x86_64（glibc）では [uv 0.13.9](https://github.com/astral-sh/uv/releases/tag/0.13.9) の `uv-x86_64-unknown-linux-gnu.tar.gz` を展開し、`uv` のあるディレクトリを PATH の先頭に追加できます。

`uv --version` で 0.13.9 を確認し、`uv python install 3.14.11` を試します。この uv の配布カタログに対象ビルドがない場合は `No download found` になります。Linux x86_64（glibc）では、[Astral の配布アーカイブ](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)を取得して展開できます。

```sh
python_dir=$(mktemp -d)
curl -fL https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz -o "$python_dir/cpython.tar.gz"
printf '%s  %s\n' a4077fcbc4043af06bde0e6739bacc660dcbacb52d39d0f69287031f6113d018 "$python_dir/cpython.tar.gz" | sha256sum -c - &&
  tar -xzf "$python_dir/cpython.tar.gz" -C "$python_dir"
"$python_dir/python/bin/python3.14" --version  # Python 3.14.11
export PATH="$python_dir/python/bin:$PATH"
```

他の OS・CPU では同リリースの対応アーカイブか、[Python 公式の 3.14.11](https://www.python.org/downloads/release/python-31411/) を使います。実行ファイルで `--version` を確認して PATH に追加するか、`apps/api` で `uv sync --locked --python /path/to/python3.14` と指定してください。依存の導入後は `(cd apps/api && uv run --locked python --version)` が `Python 3.14.11` を表示することを確認します。

リポジトリのルートから、ロックファイルを使って依存関係をインストールします。

```sh
npm --prefix apps/web ci
(cd apps/api && uv sync --locked)
```

リポジトリのルートから、API と Web の開発サーバーを別々の端末で起動します。

```sh
(cd apps/api && uv run --locked uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000)
```

```sh
npm --prefix apps/web run dev
```

[Web 画面](http://127.0.0.1:5173/)を開くと、接続中の表示に続いて API の接続結果が表示されます。Web と API を起動したまま、別の端末で次の応答を確認します。Vite は同一オリジンの `/healthz` と `/api/v1` 以下へのリクエストを API に転送します。

```sh
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/openapi.json
```

ヘルスチェックは `{"status":"ok"}`、OpenAPI は JSON を返します。両方を確認したら、API だけを停止し、Web 画面を再読み込みして通信失敗の表示を確認します。

API 起動時は OpenAPI JSON を取得できます。無効にするには、API プロセスの環境変数に `ASSET_REGISTRY_OPENAPI_ENABLED=false` を設定します。設定は[環境変数の例](apps/api/.env.example)を参照してください。

#### 型検査とビルド

```sh
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

型検査とビルドをまとめて実行するには `npm --prefix apps/web run check` を使います。成果物の出力先は `apps/web/dist/` です。Vite の開発サーバー以外で配信する場合は、同一オリジンの `/healthz` と `/api/v1` 以下を API に転送します。

#### OpenAPI 契約

[正本](docs/openapi.json)を実装と比較するには、リポジトリのルートで次を実行します。サーバーの起動は不要です。キーをソートした JSON を出力し、差分がなければ `diff` は何も表示しません。

```sh
contract=$(mktemp)
(cd apps/api && uv run --locked python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))') > "$contract" &&
  diff -u docs/openapi.json "$contract"
```

意図した契約変更の場合は差分を確認し、`cp "$contract" docs/openapi.json` で正本を更新して実装とともにレビューします。

</details>

## 品質検査

<details>
<summary>検査コマンドと実行条件を表示</summary>

ホスト開発手順の固定ツールとロックファイルで依存を導入してから、[M1-04 で整備した品質管理・自動テスト・CI 基盤](docs/m1-04-review-response.md#第2回独立レビューと最終承認)の共通コマンドを実行します。API の行カバレッジは単体テストと隔離した PostgreSQL での統合テストを合わせて計測します。

DB 試験には Docker Compose、Bash、`python3`、`setsid` が必要です。E2E は下記の手順で取得する Chromium を起動できる Linux 環境で実行してください。

```sh
npm --prefix apps/web run check
npm --prefix apps/web run test:coverage
(cd apps/api && uv run --locked ruff check . && uv run --locked ruff format --check .)
(cd apps/api && uv run --locked mypy app migrations scripts tests)
./scripts/test-db.sh coverage
./scripts/check-contract.sh
./scripts/test-db.sh integration
apps/web/node_modules/.bin/playwright install chromium
./scripts/test-db.sh e2e
./scripts/check-dependencies.sh
./scripts/check-secrets.sh
```

Docker 検証スクリプトは隔離プロジェクトを作成し、終了時に回収します。準備確認の障害試験は `./scripts/test-db.sh fault` で実行します。[テスト戦略](docs/test-strategy.md)、[M1-04 検証記録](docs/m1-04-verification.md)、[M1-05 検証記録](docs/m1-05-verification.md)を参照してください。

</details>

## プロジェクト文書

- [システム仕様書](docs/specification.md)
- [開発計画](docs/development-plan.md)
- [貢献規約](CONTRIBUTING.md)
- [AI 開発方針](docs/ai-development-policy.md)
- [テスト戦略](docs/test-strategy.md)
- [アーキテクチャ](docs/architecture.md)
- [設計判断記録（ADR）](docs/adr/README.md)
- [M1-03 のレビューと未検証事項](docs/m1-03-review-response.md#未検証事項の引き継ぎ)
- [開発フロー](docs/development-workflow.md)
- [M2-02 の開発記録](docs/development-log-2026-12-28.md#m2-02-資産管理-api)
- [第1回・第2回独立レビューの概要](docs/reviews/m2-02-summary.md)

## ライセンス

プロジェクト本体には [MIT License](LICENSE) が適用されます。第三者の依存ライブラリとテンプレートの表示は[第三者ライセンスの確認記録](docs/third-party-licenses.md)を参照してください。
