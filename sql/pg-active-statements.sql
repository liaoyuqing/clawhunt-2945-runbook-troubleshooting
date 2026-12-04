-- 当前正在执行的语句与等待事件：抓现场用。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/pg-active-statements.sql
SELECT
    pid,
    coalesce(application_name, '(unset)')              AS app,
    state,
    wait_event_type,
    wait_event,
    round(extract(epoch FROM (now() - query_start))::numeric, 1) AS running_s,
    left(regexp_replace(query, '\s+', ' ', 'g'), 160) AS query_head
FROM pg_stat_activity
WHERE backend_type = 'client backend'
  AND state = 'active'
  AND pid <> pg_backend_pid()
ORDER BY query_start ASC;
