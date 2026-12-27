# M2-01 独立設計レビュー概要

[Issue #15](https://github.com/AkiraMiyakoda/asset-registry/issues/15)・[PR #16](https://github.com/AkiraMiyakoda/asset-registry/pull/16)。仕様 v0.1.0、D-05 の資産部分と D-M2-01〜12 が対象。以下は公開可能な判定概要で、非公開原文は管理者が別途保管する。

| 回 | 対象・必須 CI | 結果 |
| --- | --- | --- |
| 第1回 | [2d857df55154a76cc63402acff049519461b34a7](https://github.com/AkiraMiyakoda/asset-registry/commit/2d857df55154a76cc63402acff049519461b34a7)・[7件成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52162915969) | Critical 0、High 0、Medium 2、Low 2。管理者が必須2件と任意2件の全件対応を承認 |
| 第2回 | [efe08ff5f2c9afbcb708bd715edac79989d00f29](https://github.com/AkiraMiyakoda/asset-registry/commit/efe08ff5f2c9afbcb708bd715edac79989d00f29)・[7件成功](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52165162778) | [4件と関連差分](../m2-01-review-01-response.md)を限定再審査。新規 Critical・High・Medium・Low 各0件、必須修正0件 |

| 指摘 | 第1回 | 第2回 | 設計で明確にした点 |
| --- | --- | --- | --- |
| M201-01 | Medium | Resolved | 有効なセッションと履歴の識別子を照合し、一致前に旧検索条件を送信しない |
| M201-02 | Medium | Resolved | Docker とホストのアクセスログ抑止、正常時と拒否時の標準出力・標準エラーの検査 |
| M201-03 | Low | Resolved | 初回の内部セッションと Principal を固定し、待機後と監査後に再確認する保証範囲 |
| M201-04 | Low | Resolved | API の厳格な整数検査と Web の JSON デコード後の安全整数検査の区別 |

**Resolved は設計上の解消を示す。** 新機能は未実装で、動作は未検証。CI は既存機能の回帰を確認した。[管理者の最終承認](../m2-01-design.md#人間による最終承認)と[後続の検証条件](../test-strategy.md#m2-01-第1回指摘に対応する追加検証)を参照。
