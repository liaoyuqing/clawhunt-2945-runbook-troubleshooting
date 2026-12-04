-- 同一自然日在两种时区口径下的汇总对比，用于量化统计偏差。
-- 性质：只读。
-- 用法：psql -X -A -F "|" -d "$PG_DSN" -f sql/timezone-daily-compare.sql -v day=2026-08-01
WITH bounds AS (
    SELECT (:'day'::date)::timestamp                          AS day_start,
           (:'day'::date + 1)::timestamp                      AS day_end
)
SELECT
    '按 UTC 切日' AS basis,
    count(*)      AS records
FROM member m, bounds b
WHERE m.created_at >= b.day_start AT TIME ZONE 'UTC'
  AND m.created_at <  b.day_end   AT TIME ZONE 'UTC'
UNION ALL
SELECT
    '按业务时区切日' AS basis,
    count(*)        AS records
FROM member m, bounds b
WHERE m.created_at >= b.day_start AT TIME ZONE 'Asia/Shanghai'
  AND m.created_at <  b.day_end   AT TIME ZONE 'Asia/Shanghai';
