-- 按总耗时排序的语句榜：单次耗时 x 调用次数，优先处理真正吃资源的那条。
-- 性质：只读（依赖 pg_stat_statements 扩展已安装）。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-slow-statements.sql
SELECT
    calls,
    round(total_exec_time::numeric, 1) AS total_ms,
    round(mean_exec_time::numeric, 2)  AS mean_ms,
    round((100 * total_exec_time / nullif(sum(total_exec_time) OVER (), 0))::numeric, 2) AS pct_of_total,
    rows,
    left(regexp_replace(query, '\s+', ' ', 'g'), 140) AS query_head
FROM pg_stat_statements
WHERE query NOT ILIKE '%pg_stat_statements%'
ORDER BY total_exec_time DESC
LIMIT 20;
