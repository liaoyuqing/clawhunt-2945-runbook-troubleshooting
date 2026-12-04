-- pgvector 向量表的规模、索引定义与使用情况。
-- 性质：只读（单独查询 vector_dims 在空表时返回 NULL，属正常）。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pgvector-index-status.sql
SELECT
    c.relname                             AS table_name,
    c.reltuples::bigint                   AS estimated_rows,
    pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size,
    coalesce(s.seq_scan, 0)               AS seq_scan,
    coalesce(s.n_tup_ins, 0)              AS inserts,
    coalesce(s.n_tup_upd, 0)              AS updates
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
WHERE n.nspname = 'public'
  AND c.relname = 'kb_chunk';

SELECT
    i.relname                             AS index_name,
    am.amname                             AS method,
    pg_get_indexdef(i.oid)                AS definition,
    coalesce(s.idx_scan, 0)               AS idx_scan,
    pg_size_pretty(pg_relation_size(i.oid)) AS index_size
FROM pg_index x
JOIN pg_class i ON i.oid = x.indexrelid
JOIN pg_class t ON t.oid = x.indrelid
JOIN pg_am am   ON am.oid = i.relam
LEFT JOIN pg_stat_user_indexes s ON s.indexrelid = i.oid
WHERE t.relname = 'kb_chunk';
