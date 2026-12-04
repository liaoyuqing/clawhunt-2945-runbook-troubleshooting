-- 长事务与长会话排序：定位占用连接最久的会话。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-long-transactions.sql
SELECT
    pid,
    coalesce(application_name, '(unset)')                       AS app,
    state,
    now() - xact_start                                          AS xact_age,
    now() - query_start                                         AS query_age,
    wait_event_type,
    wait_event,
    left(regexp_replace(query, '\s+', ' ', 'g'), 120)          AS query_head
FROM pg_stat_activity
WHERE backend_type = 'client backend'
  AND xact_start IS NOT NULL
ORDER BY xact_start ASC
LIMIT 10;
