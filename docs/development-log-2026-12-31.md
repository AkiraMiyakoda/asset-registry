# 2026-12-31 開発記録

## M3-06 第1段階

12月30日の管理者判断D-M306-01〜03に基づき、[Issue #37](https://github.com/AkiraMiyakoda/asset-registry/issues/37)で取引識別・観測解除を同時改善。[再評価・条件別試験・初回停止と再検査](m3-06-stage-1.md)に記録。M302-03・04の解消判定は限定独立レビューに委ねる。移行・製品実装は別途指示後。

## M3-06 第1段階の限定レビュー指摘対応

管理者はM302-04のResolvedを承認、M302-03を未解消として維持。M306-01・02の必須修正とM306-03の任意改善を採用した。[診断・再実行経緯と保証境界](m3-06-review-01-response.md)を記録。判定は第2回限定独立レビューへ引き継ぐ。

## M3-06 第1段階 第2回限定レビュー指摘対応

管理者はM306-04〜07を必須として採用。M302-04の解消を維持しM302-03とM306-01〜03は未解消のまま、[自己検査と第3回への引継ぎ](m3-06-review-02-response.md)を記録。現行の同期ドライバの書込結果を取得できたため、製品側の試験用処理・移行・追加依存は不要。第2段階は別途判断。

## M3-06 第1段階の人間承認

[限定レビュー3回](reviews/m3-06-stage-1-summary.md)を経て[試験基盤の完了とDB移行段階への着手](m3-06-stage-1.md#第1段階の管理者承認)を管理者が承認。旧判断を当時の記録として残す。承認文書だけのコミットを次段階の起点とする。case-26原因未確定。

## M3-06 第2段階　DB移行と新列の回収検査

[着手基準・移行経路・回収計画・初回不合格と再検査](m3-06-stage-2.md)。専用PostgreSQLで旧6表を保持して移行し、管理用の合成書込を予約と業務に分けた。T5は通常・最適化各205件。製品は永続化定義と初期CLIの互換に限定。後続の認証・失効機能の動作判定は保留する。

## M3-06 第2段階 第1回限定独立レビュー対応

管理者がM306-08〜11を必須とした。[移行前提・取引内保存・初期発行・通常回収の検証記録](m3-06-stage-2-review-01-response.md)。第1段階の解消済み9件は維持。回収拒否に対して試験操作の宣言・プロセス間の証跡受渡しを是正。第2段階の完了承認と第3段階の開始は別判断とする。

## M3-06 第2段階 第2回限定独立レビュー中断

管理者は[中断と証跡区分](m3-06-stage-2-review-02-interrupted.md)および条件付き移行の管理方針を承認。M306-08〜11を[検証延期台帳](m3-06-verification-deferred.md)に登録。第1段階承認は維持。第2段階の正式承認保留、第3段階の開始判断は人間に留保。旧版での指摘、修正後771件の報告と独立実測を区別した。技術判断・品質基準の変更なし。PR #38はDraft、Issue #37はOPEN。今回の作業で対象検証は再開していない。

## 2026-12-31　M3-08個別決裁の反映

管理者が個別再評価とM306-S3-V01の追加限定独立レビュー結果を確認。[5件の理由と導入前条件](m3-08-deferred-assessment.md#個別受容の理由と導入前条件)を記録。以前の延期表記は各工程当時の判断。M3-06〜08の正式完了、M4正式移行とも保留。今回の追加試験なし。 [台帳](m3-06-verification-deferred.md#管理者決裁)のM306-08〜11・M306-S3-V01はすべてAccepted（非運用の限定ポートフォリオのみ）。未確認事項は[総合判定資料](m3-08-completion-assessment.md)へ引き継ぐ。

## 2026-12-31 追補　M3-07統合後の判断

製品基準は main `c9b0ec29a82c6e1becdfb1c72678838076d72007`。この追補より前の判断は各時点の記録として維持する。

### M3-06・07の正式完了まで

[初回失敗と原因調査](m3-06-ci-52926558912.md)では [52926558912](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52926558912) が5/7、API行78.13%。契約試験の旧19操作期待と現行24操作の差、セッション再照会SQLと試験側の分類の差を確認した。統合の全失敗を同一原因とは断定しない。e0082e02034ab3bdc2ef5c3685257939e11fb013 と e3e780cd15fc780c94b417291d020080667bfa93 で契約期待値と試験基盤を修正し、限定独立静的レビューに合格。当時の公開承認条件と提出範囲が一致せず、公開審査で拒否され提出を停止した。管理者がこの2コミットに限って通常pushと通常CIを明示承認した後、正式な再評価を経て公開した。その他の未公開成果は対象外とした。M306-CI-R01-01・02はLow・Accepted、改善未実施。

|工程・決裁|提出HEAD → main|マージ前 → 後の通常CI|各回の成功数と行カバレッジ|
|---|---|---|---|
|[PR #38](https://github.com/AkiraMiyakoda/asset-registry/pull/38)・[M3-06決裁](https://github.com/AkiraMiyakoda/asset-registry/pull/38#issuecomment-8248985902)|e3e780cd15fc780c94b417291d020080667bfa93 → 2f2d13a610da0c978e3ffcdc84e8832daa6ea0a0|[52930008792](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52930008792) → [52931277404](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52931277404)|887件（728＋124＋35）、API 93.85%、Web 92.91%|
|[PR #39](https://github.com/AkiraMiyakoda/asset-registry/pull/39)・[M3-07決裁](https://github.com/AkiraMiyakoda/asset-registry/pull/39#issuecomment-8250237949)|07cdc84036c364c70eccd56436ebacd42fb199f9 → c9b0ec29a82c6e1becdfb1c72678838076d72007|[52934604345](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52934604345) → [52936089390](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52936089390)|1,004件（728＋241＋35）、API 93.85%、Web 94.63%|

全4回それぞれ必須7/7、失敗・エラー・スキップ各0、公開4/4の対象SHA・SHA-256・ZIP・明細照合済み。M3-06（第2〜4段階含む）は[Issue #37完了](https://github.com/AkiraMiyakoda/asset-registry/issues/37#issuecomment-8248986278)。M3-07は [52932926381](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52932926381) の後に提出枝へmainを取り込んだ。比較したコミットは下表のとおり。両工程の正式完了は非運用ポートフォリオ限定。これらは承認済みの履歴で、今回の資料版での再測定はない。

### PR #39の比較対象

次の各組の共通ツリーは `6d4355e0ad91d2b91838e86c9af804f1fb357709`。CI用マージ参照は統合時の照合記録に基づく。

|比較元|比較先|
|---|---|
|Run 52932926381 のCI用マージ参照 `e9d60cd666807f2fe59cf399c0813d36cad647b5`|main取り込み後の提出HEAD `07cdc84036c364c70eccd56436ebacd42fb199f9`|
|同じ取り込み後HEAD `07cdc84036c364c70eccd56436ebacd42fb199f9`|Run 52934604345 のCI用マージ参照 `bb50ab6a621275b6c39314c408537dd1baf4c8ec`|
|同じ取り込み後HEAD `07cdc84036c364c70eccd56436ebacd42fb199f9`|Run 52936089390 の統合後main `c9b0ec29a82c6e1becdfb1c72678838076d72007`|

取り込み前の提出HEAD `0ec6b54a5028b837058e3bcf9fcfcc9645e37685` のツリーは `ccd7178b9374c0e2dd59d1aac11c784d2420e28a`。初回Runで比較したのはmainとの合成結果であり、この提出HEAD自体は上表の一致対象に含めない。

## M3非運用ポートフォリオの最終決裁

2026-12-31、製品基準 `c9b0ec29a82c6e1becdfb1c72678838076d72007`、評価資料 `6e0fcbd03191aa1741d45aefa312180c23f4f11c`。管理者は[第2回の新規指摘0件と3件の解消](m3-08-verification-plan.md#独立静的レビュー終了記録)を確認し、独立静的レビューを終了。[限定完成10項目](m3-08-completion-assessment.md#現在の判定)を承認した。既存5件の限定受容、未実証3件の評価対象外、正式工程と運用の保留を維持する。決裁追記版のCIは上記製品基準版の集計に含めない。
