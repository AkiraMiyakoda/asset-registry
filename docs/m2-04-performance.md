# M2-04 集計・検索の SQL 予備測定

2026-12-28。[総合検証](m2-04-verification.md)の補足。専用 Compose プロジェクト内で測定した。正式な NFR-005 の判定は M5 で行う。

## 条件と手順

- Linux 7.0.0-56-generic x86_64、Intel Core Ultra 7 270K Plus。Docker 29.10.2 が認識した論理 CPU 24、メモリ約61.1 GiB。PostgreSQL 18.7、shared_buffers 128 MB、work_mem 4 MB。CPython 3.14.11 とロック済み SQLAlchemy を使用。専用ホストではなく他の処理の影響を除外していない。
- 通常試験と別プロジェクトで、既存の試験起動・終了処理を使った一時測定用スクリプトを実行した。試験 DB 名・ポート・コンテナのラベルを照合し、5表の排他ロック、共通枠の固定キーと件数、試行数ゼロ、他のデータがないことを確認した。初回の測定は失敗し、試験データの投入を SQLAlchemy の text 経由に変更して、新しい環境で最初から再測定した。初回の数値は使っていない。
- asset_migrator の単一トランザクションで架空の1万件を生成した。4状態各2,500件、20カテゴリ各500件、各状態とカテゴリの組は125件。会議を含む名前は1,000件。ANALYZE 後に集計値を検査した。終了時に投入した1万件をロールバックし、再ロックして実データを確認した。実データ、共用 DB、個別 DELETE は使用していない。
- [集計](../apps/api/app/api/dashboard.py)と[一覧](../apps/api/app/api/assets.py)の実装から測定用の値を埋め込んでコンパイルした SQL に EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) を付けた。各条件1回のウォームアップ後、同じ接続で20回ずつ順次実行。Execution Time の中央値、昇順19番目の p95、最大値を ms で示す。プラン作成・通信・セッション照合・応答整形は含まない。実アプリの権限、バインド変数、コールドキャッシュ、競合時の性能を再現したものではない。

## 測定後のデータと統計情報

[第1回独立レビュー](reviews/m2-04-summary.md)の再測定では、投入した10,000件がロールバックされ、対象5表の実データはすべて測定開始前と一致した。一方、PostgreSQL の資産テーブルの統計情報は一部が残り、開始前とロールバック後を比較すると `reltuples` は -1 から 10,000、`relpages` は 0 から 158 に変わった。行数の推定値が残っていても、投入した資産行は残っていない。

実データの原子性を確認しても、統計情報まで開始前に戻る保証はない。測定専用の隔離 DB はボリュームごと回収した。既存開発 DB や製品データへの影響はない。この訂正（M204-01）は測定条件や以下の実測値を変更しない。

## 測定結果

| 条件 | 中央値 | p95 | 最大 | 主なプラン |
| --- | ---: | ---: | ---: | --- |
| 集計 | 0.6745 | 0.703 | 0.726 | Seq Scan → Aggregate |
| 一覧先頭20件 | 2.9475 | 2.996 | 3.003 | Seq Scan → CTE・件数集計・top-N heapsort |
| キーワード「会議」 | 2.7320 | 2.754 | 2.786 | Seq Scan → CTE・件数集計・top-N heapsort |
| 除籍済み | 0.9970 | 1.029 | 1.036 | Seq Scan → CTE・件数集計・top-N heapsort |
| 分類-00 | 0.2085 | 0.248 | 0.271 | Bitmap Index Scan → Bitmap Heap Scan → CTE・件数集計・top-N heapsort |
| 利用可能かつ分類-00 | 0.1060 | 0.117 | 0.135 | Bitmap Index Scan → Bitmap Heap Scan → CTE・件数集計・top-N heapsort |
| 500ページ目 | 3.2990 | 3.385 | 3.424 | Seq Scan → CTE・件数集計・quicksort |

カテゴリ条件では既存の assets_category_code が使われた。集計は全行を1回走査した。中間一致検索も全行を読み、深いページでは先頭からの並べ替えが必要だった。全条件で一時ブロックの書き出しは0。今回の条件では新しい索引や集計表の必要性を示す結果は得られなかった。件数・偏り・並行数が増えた場合は走査とソートを再評価する。監査10万件・20同時利用相当の一覧・検索 API の p95 500 ms 以下という暫定目標への適合や本番性能は未判定。

## データ分布を決めた SQL と実測明細

以下は隔離・所有確認後の測定部分の記録。各プランは最終回のノードを親から順に示し、括弧内は出力行数。

```sql
INSERT INTO asset_registry.assets (id,asset_code,name,category,status)
SELECT gen_random_uuid(), 'EQ-'||lpad(i::text,5,'0'),
       CASE WHEN i%10=0 THEN '会議用端末 ' ELSE '検証用端末 ' END || i,
       '分類-'||lpad((i%20)::text,2,'0'),
       (ARRAY['AVAILABLE','ON_LOAN','MAINTENANCE','RETIRED'])[1+((i-1)/20)%4]
FROM generate_series(1,10000) i;
ANALYZE asset_registry.assets;
```

<details>
<summary>集計</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
SELECT count(*) AS total, count(*) FILTER (WHERE asset_registry.assets.status = 'AVAILABLE') AS "AVAILABLE", count(*) FILTER (WHERE asset_registry.assets.status = 'ON_LOAN') AS "ON_LOAN", count(*) FILTER (WHERE asset_registry.assets.status = 'MAINTENANCE') AS "MAINTENANCE", count(*) FILTER (WHERE asset_registry.assets.status = 'RETIRED') AS "RETIRED"
FROM asset_registry.assets;
```

実行計画　Aggregate (1) / Seq Scan (10000)

実測 ms　0.726, 0.691, 0.703, 0.699, 0.681, 0.673, 0.672, 0.665, 0.671, 0.664, 0.676, 0.673, 0.670, 0.667, 0.672, 0.679, 0.670, 0.699, 0.677, 0.702

</details>

<details>
<summary>一覧先頭20件</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 0)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Seq Scan (10000) / Nested Loop (20) / Aggregate (1) / CTE Scan (10000) / Limit (20) / Sort (20) top-N heapsort / CTE Scan (10000)

実測 ms　2.973, 2.922, 2.913, 2.921, 2.996, 3.003, 2.952, 2.922, 2.952, 2.904, 2.951, 2.980, 2.955, 2.929, 2.923, 2.959, 2.933, 2.944, 2.957, 2.941

</details>

<details>
<summary>キーワード「会議」</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets
WHERE asset_registry.assets.asset_code ILIKE '%会議%' ESCAPE '!' OR asset_registry.assets.name ILIKE '%会議%' ESCAPE '!'),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 0)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Seq Scan (1000) / Nested Loop (20) / Aggregate (1) / CTE Scan (1000) / Limit (20) / Sort (20) top-N heapsort / CTE Scan (1000)

実測 ms　2.740, 2.686, 2.751, 2.713, 2.725, 2.733, 2.731, 2.721, 2.750, 2.716, 2.704, 2.716, 2.730, 2.744, 2.754, 2.786, 2.722, 2.743, 2.743, 2.735

</details>

<details>
<summary>除籍済み</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets
WHERE asset_registry.assets.status = 'RETIRED'),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 0)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Seq Scan (2500) / Nested Loop (20) / Aggregate (1) / CTE Scan (2500) / Limit (20) / Sort (20) top-N heapsort / CTE Scan (2500)

実測 ms　1.036, 0.989, 0.988, 0.983, 0.998, 0.997, 1.002, 1.003, 0.997, 1.011, 0.997, 1.015, 0.999, 1.005, 1.029, 0.976, 0.972, 0.986, 0.978, 0.972

</details>

<details>
<summary>分類-00</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets
WHERE asset_registry.assets.category = '分類-00'),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 0)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Bitmap Heap Scan (500) / Bitmap Index Scan (500) assets_category_code / Nested Loop (20) / Aggregate (1) / CTE Scan (500) / Limit (20) / Sort (20) top-N heapsort / CTE Scan (500)

実測 ms　0.230, 0.225, 0.231, 0.227, 0.246, 0.248, 0.229, 0.210, 0.207, 0.203, 0.271, 0.229, 0.207, 0.204, 0.203, 0.201, 0.200, 0.201, 0.198, 0.199

</details>

<details>
<summary>利用可能かつ分類-00</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets
WHERE asset_registry.assets.category = '分類-00' AND asset_registry.assets.status = 'AVAILABLE'),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 0)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Bitmap Heap Scan (125) / Bitmap Index Scan (500) assets_category_code / Nested Loop (20) / Aggregate (1) / CTE Scan (125) / Limit (20) / Sort (20) top-N heapsort / CTE Scan (125)

実測 ms　0.117, 0.108, 0.107, 0.106, 0.109, 0.108, 0.104, 0.104, 0.135, 0.115, 0.108, 0.106, 0.105, 0.104, 0.103, 0.103, 0.104, 0.102, 0.101, 0.109

</details>

<details>
<summary>500ページ目</summary>

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
WITH filtered AS
(SELECT asset_registry.assets.id AS id, asset_registry.assets.asset_code AS asset_code, asset_registry.assets.name AS name, asset_registry.assets.category AS category, asset_registry.assets.status AS status, asset_registry.assets.updated_at AS updated_at
FROM asset_registry.assets),
totals AS
(SELECT count(*) AS total
FROM filtered),
page_rows AS
(SELECT filtered.id AS id, filtered.asset_code AS asset_code, filtered.name AS name, filtered.category AS category, filtered.status AS status, filtered.updated_at AS updated_at
FROM filtered ORDER BY filtered.asset_code, filtered.id
 LIMIT 20 OFFSET 9980)
 SELECT totals.total, page_rows.id, page_rows.asset_code, page_rows.name, page_rows.category, page_rows.status, page_rows.updated_at
FROM totals LEFT OUTER JOIN page_rows ON true ORDER BY page_rows.asset_code, page_rows.id;
```

実行計画　Sort (20) quicksort / Seq Scan (10000) / Nested Loop (20) / Aggregate (1) / CTE Scan (10000) / Limit (20) / Sort (10000) quicksort / CTE Scan (10000)

実測 ms　3.373, 3.262, 3.245, 3.262, 3.385, 3.341, 3.344, 3.284, 3.275, 3.297, 3.298, 3.346, 3.293, 3.297, 3.311, 3.330, 3.424, 3.320, 3.300, 3.242

</details>
