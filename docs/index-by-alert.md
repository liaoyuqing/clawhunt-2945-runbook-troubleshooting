# 速查索引：按告警名称查故障条目

> 本文件由 `scripts/build_index.py` 从 `docs/troubleshooting-runbook.md` 生成，请勿手工编辑；
> 条目变更后重新生成即可。检索大小写不敏感，主告警名与别名都能命中同一条目。

- 条目总数：15
- 告警名总数：45（主告警名 15 个，别名 30 个）
- 机读版本：`docs/index-by-alert.csv`、`data/index.json`

## 索引表

| 告警名称 | 类型 | 条目 | 故障名称 | 级别 | 条目起始行 |
| --- | --- | --- | --- | --- | --- |
| `API_5XX_RATE_HIGH` | 主告警名 | F01 | 接口大量 502 / 504 | P1 | 23 |
| `API_GATEWAY_5XX` | 别名 | F01 | 接口大量 502 / 504 | P1 | 23 |
| `UPSTREAM_TIMEOUT` | 别名 | F01 | 接口大量 502 / 504 | P1 | 23 |
| `DB_POOL_SATURATED` | 主告警名 | F02 | 数据库连接池耗尽 | P1 | 146 |
| `DB_CONN_EXHAUSTED` | 别名 | F02 | 数据库连接池耗尽 | P1 | 146 |
| `PG_CONNECTIONS_HIGH` | 别名 | F02 | 数据库连接池耗尽 | P1 | 146 |
| `DB_SLOW_QUERY` | 主告警名 | F03 | 慢查询拖垮数据库 | P1 | 263 |
| `DB_SLOW_QUERY_P95` | 别名 | F03 | 慢查询拖垮数据库 | P1 | 263 |
| `PG_ACTIVE_SESSIONS_HIGH` | 别名 | F03 | 慢查询拖垮数据库 | P1 | 263 |
| `VECTOR_SEARCH_LATENCY_HIGH` | 主告警名 | F04 | pgvector 向量检索变慢 | P2 | 382 |
| `KB_RETRIEVAL_SLOW` | 别名 | F04 | pgvector 向量检索变慢 | P2 | 382 |
| `PGVECTOR_SLOW` | 别名 | F04 | pgvector 向量检索变慢 | P2 | 382 |
| `REDIS_MEMORY_HIGH` | 主告警名 | F05 | Redis 内存打满导致缓存写入失败 | P1 | 502 |
| `CACHE_WRITE_FAILED` | 别名 | F05 | Redis 内存打满导致缓存写入失败 | P1 | 502 |
| `REDIS_MAXMEMORY_REACHED` | 别名 | F05 | Redis 内存打满导致缓存写入失败 | P1 | 502 |
| `QUEUE_BACKLOG_HIGH` | 主告警名 | F06 | 异步任务队列积压 | P2 | 619 |
| `ASYNC_QUEUE_DELAY` | 别名 | F06 | 异步任务队列积压 | P2 | 619 |
| `WORKER_LAG_HIGH` | 别名 | F06 | 异步任务队列积压 | P2 | 619 |
| `CRON_MISSED_OR_DUPLICATED` | 主告警名 | F07 | 定时任务未执行或重复执行 | P2 | 736 |
| `CRON_DUPLICATE_RUN` | 别名 | F07 | 定时任务未执行或重复执行 | P2 | 736 |
| `SCHEDULER_SKIPPED` | 别名 | F07 | 定时任务未执行或重复执行 | P2 | 736 |
| `OSS_UPLOAD_FAILED` | 主告警名 | F08 | 对象存储上传失败 | P2 | 854 |
| `FILE_UPLOAD_5XX` | 别名 | F08 | 对象存储上传失败 | P2 | 854 |
| `STORAGE_PUT_ERROR` | 别名 | F08 | 对象存储上传失败 | P2 | 854 |
| `TLS_CERT_EXPIRING` | 主告警名 | F09 | HTTPS 证书过期 | P1 | 975 |
| `CERT_EXPIRED` | 别名 | F09 | HTTPS 证书过期 | P1 | 975 |
| `HTTPS_HANDSHAKE_FAILED` | 别名 | F09 | HTTPS 证书过期 | P1 | 975 |
| `WX_LOGIN_FAILED` | 主告警名 | F10 | 小程序登录失败（登录凭证换取会话失败） | P1 | 1099 |
| `MINIAPP_LOGIN_ERROR` | 别名 | F10 | 小程序登录失败（登录凭证换取会话失败） | P1 | 1099 |
| `WX_CODE2SESSION_ERROR` | 别名 | F10 | 小程序登录失败（登录凭证换取会话失败） | P1 | 1099 |
| `WX_SUBSCRIBE_SEND_FAILED` | 主告警名 | F11 | 订阅消息发送失败 | P2 | 1218 |
| `SUBSCRIBE_MSG_ERROR` | 别名 | F11 | 订阅消息发送失败 | P2 | 1218 |
| `TEMPLATE_MSG_FAILED` | 别名 | F11 | 订阅消息发送失败 | P2 | 1218 |
| `AI_ASSIST_DEGRADED` | 主告警名 | F12 | AI 工具调用超时或模型服务不可用 | P2 | 1338 |
| `LLM_TIMEOUT` | 别名 | F12 | AI 工具调用超时或模型服务不可用 | P2 | 1338 |
| `MODEL_SERVICE_UNAVAILABLE` | 别名 | F12 | AI 工具调用超时或模型服务不可用 | P2 | 1338 |
| `WEB_ASSET_VERSION_MISMATCH` | 主告警名 | F13 | 工作台前端白屏（静态资源版本不一致） | P2 | 1460 |
| `CHUNK_LOAD_ERROR` | 别名 | F13 | 工作台前端白屏（静态资源版本不一致） | P2 | 1460 |
| `FRONTEND_WHITE_SCREEN` | 别名 | F13 | 工作台前端白屏（静态资源版本不一致） | P2 | 1460 |
| `STATS_TIMEZONE_DRIFT` | 主告警名 | F14 | 时区导致的统计偏差 | P2 | 1584 |
| `CRON_TIMEZONE_MISMATCH` | 别名 | F14 | 时区导致的统计偏差 | P2 | 1584 |
| `REPORT_DATE_OFFSET` | 别名 | F14 | 时区导致的统计偏差 | P2 | 1584 |
| `DISK_USAGE_HIGH` | 主告警名 | F15 | 磁盘被日志写满 | P1 | 1704 |
| `DISK_FULL` | 别名 | F15 | 磁盘被日志写满 | P1 | 1704 |
| `LOG_VOLUME_FULL` | 别名 | F15 | 磁盘被日志写满 | P1 | 1704 |

## 按级别分组的条目

- P1：F01、F02、F03、F05、F09、F10、F15
- P2：F04、F06、F07、F08、F11、F12、F13、F14

## 检索示例

```bash
# 在索引里按告警名检索（大小写不敏感）
grep -i REDIS_MEMORY_HIGH docs/index-by-alert.md
# 在 CSV 里按同一关键字检索
grep -i REDIS_MEMORY_HIGH docs/index-by-alert.csv
# 用脚本检索（返回条目编号与起始行）
python scripts/lookup_alert.py REDIS_MEMORY_HIGH
```
