-- 表的索引清单与扫描次数：索引是否存在、是否被优化器选中。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-index-usage.sql
SELECT
    t.relname                          AS table_name,
    i.relname                          AS index_name,
    pg_size_pretty(pg_relation_size(i.oid)) AS index_size,
    coalesce(s.idx_scan, 0)            AS idx_scan,
    coalesce(s.idx_tup_read, 0)        AS idx_tup_read,
    pg_get_indexdef(i.oid)             AS definition
FROM pg_index x
JOIN pg_class i   ON i.oid = x.indexrelid
JOIN pg_class t   ON t.oid = x.indrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
LEFT JOIN pg_stat_user_indexes s ON s.indexrelid = i.oid
WHERE n.nspname = 'public'
  AND t.relkind = 'r'
ORDER BY t.relname, i.relname;
