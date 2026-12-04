# 验收标准对照与实测证据

本文件把订单的四条验收标准、正文里的承诺与仓库中的实际产物、可复跑的证据文件逐条对齐。所有数字由 `python scripts/run_all.py` 现算，对应日志在 `evidence/logs/`。

## 一、验收标准 × 承诺 × 产物 × 证据

| # | 验收标准 | 承诺的实现方式 | 实际产物 | 复跑命令 | 证据文件与关键行 |
| --- | --- | --- | --- | --- | --- |
| AC1 | 不少于 15 个故障条目，每个条目含现象/可能原因/定位步骤/处理步骤/验证方式/预防措施 6 部分 | 15 个固定结构条目，六段标题固定顺序，解析器强制校验 | `docs/troubleshooting-runbook.md` 中 `## F01`–`## F15` | `python scripts/check_runbook.py` | `evidence/logs/02-check-runbook.log`：`PASS AC1 \| 15 个条目 × 6 段落齐全，段落顺序固定` |
| AC2 | 每条标注问题级别与告警名称 | 每条元信息块含「问题级别」「告警名称」「告警别名」，全局告警名唯一 | 同上，15 个条目共 45 个告警名 | `python scripts/check_runbook.py` | `evidence/logs/02-check-runbook.log`：`PASS AC2 \| 15 条均标注级别与告警名，告警名共 45 个且无重复` |
| AC3 | 涉及写操作的处理步骤注明需值班负责人角色确认 | 代码块按 `{只读}`/`{可逆}`/`{写操作}` 标注；定位步骤禁止写操作；每个写操作块后必须有确认标注 | 60 处「需值班负责人角色确认」 | `python scripts/check_runbook.py` | `evidence/logs/02-check-runbook.log`：`PASS AC3 \| 60 个 {写操作} 步骤全部带「需值班负责人角色确认」（共 60 处标注）` |
| AC4 | 提供可按告警名称检索的速查索引表 | 索引由脚本从手册同源生成（Markdown / CSV / JSON 三份），支持按主告警名与别名检索 | `docs/index-by-alert.md`、`docs/index-by-alert.csv`、`data/index.json` | `python scripts/lookup_alert.py REDIS_MEMORY_HIGH` | `evidence/logs/05-lookup-sample.log`：`命中 REDIS_MEMORY_HIGH -> F05 …`；`04-check` 中 `PASS INDEX` 行 |

## 二、15 个条目与需求点名场景的对应

| 需求场景 | 条目 | 级别 | 主告警名 |
| --- | --- | --- | --- |
| 接口 502 / 504 | F01 接口大量 502 / 504 | P1 | `API_5XX_RATE_HIGH` |
| 连接池耗尽 | F02 数据库连接池耗尽 | P1 | `DB_POOL_SATURATED` |
| 慢查询 | F03 慢查询拖垮数据库 | P1 | `DB_SLOW_QUERY` |
| pgvector 检索变慢 | F04 pgvector 向量检索变慢 | P2 | `VECTOR_SEARCH_LATENCY_HIGH` |
| Redis 内存打满 | F05 Redis 内存打满导致缓存写入失败 | P1 | `REDIS_MEMORY_HIGH` |
| 异步队列积压 | F06 异步任务队列积压 | P2 | `QUEUE_BACKLOG_HIGH` |
| 定时任务未执行 / 重复执行 | F07 定时任务未执行或重复执行 | P2 | `CRON_MISSED_OR_DUPLICATED` |
| 对象存储上传失败 | F08 对象存储上传失败 | P2 | `OSS_UPLOAD_FAILED` |
| HTTPS 证书过期 | F09 HTTPS 证书过期 | P1 | `TLS_CERT_EXPIRING` |
| 小程序登录失败 | F10 小程序登录失败 | P1 | `WX_LOGIN_FAILED` |
| 订阅消息发送失败 | F11 订阅消息发送失败 | P2 | `WX_SUBSCRIBE_SEND_FAILED` |
| AI 工具超时降级 | F12 AI 工具调用超时或模型服务不可用 | P2 | `AI_ASSIST_DEGRADED` |
| 前端白屏 | F13 工作台前端白屏 | P2 | `WEB_ASSET_VERSION_MISMATCH` |
| 时区统计偏差 | F14 时区导致的统计偏差 | P2 | `STATS_TIMEZONE_DRIFT` |
| 磁盘被日志写满 | F15 磁盘被日志写满 | P1 | `DISK_USAGE_HIGH` |

## 三、真实运行输出（最近一次）

```text
合计 15 个条目 / 45 个告警名
PASS AC1 | 15 个条目 × 6 段落齐全，段落顺序固定
PASS AC2 | 15 条均标注级别与告警名，告警名共 45 个且无重复
PASS AC3 | 60 个 {写操作} 步骤全部带「需值班负责人角色确认」（共 60 处标注）
PASS ASSET | 正文引用的 9 个 sql/ 文件全部存在
PASS AC4 | 45 个告警名可按名检索到条目；抽样 API_5XX_RATE_HIGH -> F01（Markdown/CSV/JSON 三份一致）
PASS INDEX | 三份索引与手册重新渲染的结果逐字节一致
Ran 12 tests in 0.843s
OK
RED AS EXPECTED | drop_section_prevention | 退出码 1 | 失败项 AC1
RED AS EXPECTED | drop_entry_f15 | 退出码 1 | 失败项 AC1
RED AS EXPECTED | drop_level_f03 | 退出码 1 | 失败项 AC2
RED AS EXPECTED | duplicate_alert_f11 | 退出码 1 | 失败项 AC2
RED AS EXPECTED | drop_confirm_f08 | 退出码 1 | 失败项 AC3
RED AS EXPECTED | write_in_locate_f13 | 退出码 1 | 失败项 AC3
RED AS EXPECTED | stale_index | 退出码 1 | 失败项 AC4
命中 REDIS_MEMORY_HIGH -> F05 | Redis 内存打满导致缓存写入失败 | P1 | 主告警名 | 手册第 502 行
PASS | 未命中密钥、本机地址、真实身份或占位词（8 条规则）
ALL STEPS PASSED：6 个步骤全部退出码 0，日志见 evidence/logs/
```

## 四、怎么核对

1. 在仓库根目录执行 `python scripts/run_all.py`，控制台末行应为 `ALL STEPS PASSED`，退出码 0。
2. 对照 `evidence/logs/02-check-runbook.log` 与上表的三行 `PASS`。
3. 想验证校验确实会失败：执行 `python scripts/negative_control.py`，7 个破坏用例应全部 `RED AS EXPECTED`。
4. 想验证索引与手册一致：执行 `python scripts/build_index.py --check`，无差异时返回 0。