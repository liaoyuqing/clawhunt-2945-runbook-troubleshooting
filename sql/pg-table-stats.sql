-- 关键表的统计信息新鲜度与行数估计：判断优化器是否已被过期统计误导。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-table-stats.sql
SELECT
    relname,
    n_live_tup,
    n_dead_tup,
    last_vacuum,
    last_autovacuum,
    last_analyze,
    last_autoanalyze
FROM pg_stat_user_tables
WHERE relname IN ('member', 'opportunity', 'activity_log', 'kb_chunk', 'job_run')
ORDER BY n_live_tup DESC;
