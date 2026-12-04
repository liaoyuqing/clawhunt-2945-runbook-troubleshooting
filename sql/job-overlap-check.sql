-- 定时任务相邻执行的时间重叠检查：判断是否需要互斥或延长间隔。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/job-overlap-check.sql -v job_name=daily_stats
SELECT
    a.job_name,
    a.started_at                AS prev_start,
    a.finished_at               AS prev_end,
    b.started_at                AS next_start,
    b.finished_at               AS next_end,
    b.started_at - a.finished_at AS gap
FROM job_run a
JOIN job_run b
  ON b.job_name = a.job_name
 AND b.started_at > a.started_at
 AND b.started_at < a.finished_at
WHERE a.job_name = :'job_name'
ORDER BY a.started_at DESC
LIMIT 20;
