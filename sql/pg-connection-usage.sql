-- 连接使用总览：总量、按状态、按应用名分布，以及实例上限。
-- 性质：只读（仅查询 pg_stat_activity 与系统参数）。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-connection-usage.sql
SELECT
    current_setting('max_connections')::int                       AS max_connections,
    count(*)                                                      AS total,
    count(*) FILTER (WHERE state = 'active')                      AS active,
    count(*) FILTER (WHERE state = 'idle')                        AS idle,
    count(*) FILTER (WHERE state = 'idle in transaction')         AS idle_in_transaction,
    count(*) FILTER (WHERE state = 'idle in transaction (aborted)') AS idle_in_tx_aborted,
    round(100.0 * count(*) / current_setting('max_connections')::int, 1) AS used_pct
FROM pg_stat_activity
WHERE backend_type = 'client backend';

-- 按应用名拆分，用于区分在线服务、报表任务与外部工具。
SELECT
    coalesce(application_name, '(unset)') AS app,
    count(*)                              AS conns,
    count(*) FILTER (WHERE state = 'idle in transaction') AS long_tx
FROM pg_stat_activity
WHERE backend_type = 'client backend'
GROUP BY 1
ORDER BY conns DESC;
