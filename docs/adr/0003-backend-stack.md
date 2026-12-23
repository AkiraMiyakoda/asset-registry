# ADR-0003 バックエンド技術スタック

- 状態 採択
- 仕様 [v0.1.0](../specification.md) 第5・7・9・10節、D-03
- 要求 FR-002、NFR-004、NFR-007〜NFR-009

## 背景と判断が必要な理由

入力検証、API 契約、DB トランザクションをテストできる基盤を選ぶ。選定基準は CPython の保守期間、依存互換性、型検査と運用の容易さ。

## 選択肢

- CPython 3.14 と FastAPI。通常修正期間にある Python と型付き入力検証を利用できる。
- Python 3.13。候補だがセキュリティ修正フェーズに入り、予定 EOL は 3.14 より1年早い。
- Python 3.15。通常修正期間だが、今回確認した 3.14 向け主要バイナリの組合せを基準にすることで初期の検証範囲を絞れる。
- Django REST Framework。管理機能やフレームワーク一体型の開発に利点があるが、指定候補から移行する利益が現要件には少ない。

## 提案・判断

通常の CPython 3.14.x、FastAPI 0.168.x、Pydantic 2.x、Uvicorn の安定版を推奨する。3.14 の予定 EOL は 2030年10月。FastAPI 0.168.4 は Python 3.11 以上、Pydantic 2.9 以上、Starlette 1.6 以上を宣言する。Pydantic は 2.x に制限し、フレームワークの推移依存はロックで固定する。Pydantic core、Psycopg binary、Argon2 バインディングについて通常の CPython 3.14 で利用できる Linux 向け配布物を確認した。

同期ルートと同期 SQLAlchemy Session を基本とし、DB を使う処理は同期ワーカーで完結させる。プールとワーカーの上限を構成で管理する。入力・応答モデル、設定、型検査の範囲を明示し、API 実行時の依存をテスト・開発用依存から分離する。

## 影響と検証

同期処理はトランザクションの追跡が容易だが、接続待ちやパスワード検証でワーカーが枯渇し得る。CI で起動、契約出力、実 DB 接続とロックからの再構築を確認し、M5 に負荷を測る。全依存の Linux ロック解決と実行互換性は未確認。FastAPI・Uvicorn の固定 EOL 日付は確認できず、リリースと互換性を更新時に調べる。保守終了、再現不能な wheel、または実測上の飽和を見直し条件とする。

## 参考資料

2026-12-23 確認。[CPython サポート状況](https://devguide.python.org/versions/)、[FastAPI リリース](https://fastapi.tiangolo.com/release-notes/)、[FastAPI 0.168.4 メタデータ](https://pypi.org/pypi/fastapi/0.168.4/json)、[Pydantic core](https://pypi.org/project/pydantic-core/)、[Psycopg binary 3.3.10](https://pypi.org/project/psycopg-binary/3.3.10/)、[Argon2 バインディング](https://pypi.org/project/argon2-cffi-bindings/)、[ASGI サーバーの案内](https://fastapi.tiangolo.com/deployment/manually/)。

## 承認記録

- 2026-12-23 ユーザーが本 ADR の採択を明示的に承認（本会話）。
