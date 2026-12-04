# 会员空间平台 · 运维手册 · 常见故障排查章节

本仓库交付的是《会员空间平台运维手册》的**故障排查章节**（第 9 章）：15 个常见故障条目、配套的速查索引，以及一套可复跑的校验脚本。全部内容为纯文本，没有任何需要数据库、Redis 或云账号的运行时依赖。

- 正文章节：[docs/troubleshooting-runbook.md](docs/troubleshooting-runbook.md)
- 速查索引（人读）：[docs/index-by-alert.md](docs/index-by-alert.md)
- 速查索引（机读）：[docs/index-by-alert.csv](docs/index-by-alert.csv)、[data/index.json](data/index.json)
- 验收标准对照：[docs/EVIDENCE.md](docs/EVIDENCE.md)

## 1. 交付内容

| 路径 | 内容 |
| --- | --- |
| `docs/troubleshooting-runbook.md` | 故障排查章节正文：使用约定 + 15 个条目（F01–F15）+ 附录 A/B/C |
| `docs/index-by-alert.md` | 按告警名称检索的速查表（由脚本生成，勿手改） |
| `docs/index-by-alert.csv` | 同一份索引的 CSV 版本（人读与脚本共用） |
| `data/index.json` | 同一份索引的 JSON 版本，含条目级元数据 |
| `sql/*.sql` | 正文「定位步骤」里引用的查询脚本，共 9 个 |
| `scripts/runbook_lib.py` | 手册解析库：把 Markdown 解析成结构化条目 |
| `scripts/build_index.py` | 从手册生成三份索引（`--check` 只比对不写盘） |
| `scripts/check_runbook.py` | 交付自检：断言 4 条验收标准与资产引用 |
| `scripts/negative_control.py` | 反向对照：故意破坏约束，证明校验会变红 |
| `scripts/lookup_alert.py` | 按告警名称查条目 |
| `scripts/hygiene_check.py` | 卫生检查：密钥、本机地址、真实身份、占位词 |
| `scripts/run_all.py` | 一条命令跑完全部校验并把日志写入 `evidence/logs/` |
| `tests/test_runbook.py` | 12 个单元测试 |

## 2. 运行环境

- Python 3.11 及以上（只用标准库，无需 `pip install`）
- 无数据库、无网络、无第三方账号依赖，Windows / Linux / macOS 均可复跑

## 3. 复跑全部校验

在仓库根目录执行：

```bash
python scripts/run_all.py
```

预期输出末行：

```text
ALL STEPS PASSED：6 个步骤全部退出码 0，日志见 evidence/logs/
```

该脚本依次执行「生成索引 → 校验手册 → 单元测试 → 反向对照 → 抽样检索 → 卫生检查」，并把每一步的真实输出（含命令、退出码、耗时与 Python 版本）写入 `evidence/logs/`。

也可以逐条执行等价命令：

```bash
python scripts/build_index.py          # 重新生成索引，末行「合计 15 个条目 / 45 个告警名」
python scripts/check_runbook.py        # 期望末行「ALL CHECKS PASSED」，退出码 0
python -m unittest discover -s tests -v # 期望「Ran 12 tests ... OK」，退出码 0
python scripts/negative_control.py     # 期望 7 个用例全部「RED AS EXPECTED」，退出码 0
python scripts/lookup_alert.py REDIS_MEMORY_HIGH   # 期望「命中 REDIS_MEMORY_HIGH -> F05」
python scripts/hygiene_check.py        # 期望「PASS | 未命中密钥…」，退出码 0
```

每次运行的真实输出都落在 `evidence/logs/` 下，文件名与步骤同名（如 `02-check-runbook.log`），日志头部写明命令、退出码、耗时与 Python 版本。

## 4. 故障条目的结构

每个条目以 `## Fnn 名称` 开头，元信息 6 行（级别、主告警名、别名、影响范围、关联组件、首次响应），随后固定 6 个三级段落，顺序与标题不可改：

```text
### 现象      —— 用户看到什么、触发什么告警、告警的触发条件
### 可能原因  —— 按可能性排序的原因清单
### 定位步骤  —— 只允许 {只读} 与 {可逆} 代码块
### 处理步骤  —— 每个 {写操作} 代码块后紧跟「需值班负责人角色确认：…」
### 验证方式  —— 可量化的恢复判据
### 预防措施  —— 避免复发的工程动作
```

代码块在语言标识后带执行性质标注，取值只有三种：`{只读}`、`{可逆}`、`{写操作}`。`scripts/check_runbook.py` 会断言「定位步骤不含写操作」「每个写操作都有确认标注」。

## 5. 索引是怎么保证和条目一致的

索引不是手写的：`scripts/build_index.py` 用 `scripts/runbook_lib.py` 解析同一份 Markdown，再渲染出 Markdown / CSV / JSON 三份文件。`check_runbook.py` 会重新渲染一遍并逐字节比对，手改任何一份索引都会立刻被判为不一致。新增条目后只需重新运行 `build_index.py`。

按告警名检索的三种方式：

```bash
python scripts/lookup_alert.py REDIS_MEMORY_HIGH
grep -i redis_memory_high docs/index-by-alert.md
grep -i redis_memory_high docs/index-by-alert.csv
```

## 6. 15 个故障条目一览

| 条目 | 故障 | 级别 | 主告警名 |
| --- | --- | --- | --- |
| F01 | 接口大量 502 / 504 | P1 | `API_5XX_RATE_HIGH` |
| F02 | 数据库连接池耗尽 | P1 | `DB_POOL_SATURATED` |
| F03 | 慢查询拖垮数据库 | P1 | `DB_SLOW_QUERY` |
| F04 | pgvector 向量检索变慢 | P2 | `VECTOR_SEARCH_LATENCY_HIGH` |
| F05 | Redis 内存打满导致缓存写入失败 | P1 | `REDIS_MEMORY_HIGH` |
| F06 | 异步任务队列积压 | P2 | `QUEUE_BACKLOG_HIGH` |
| F07 | 定时任务未执行或重复执行 | P2 | `CRON_MISSED_OR_DUPLICATED` |
| F08 | 对象存储上传失败 | P2 | `OSS_UPLOAD_FAILED` |
| F09 | HTTPS 证书过期 | P1 | `TLS_CERT_EXPIRING` |
| F10 | 小程序登录失败（登录凭证换取会话失败） | P1 | `WX_LOGIN_FAILED` |
| F11 | 订阅消息发送失败 | P2 | `WX_SUBSCRIBE_SEND_FAILED` |
| F12 | AI 工具调用超时或模型服务不可用 | P2 | `AI_ASSIST_DEGRADED` |
| F13 | 工作台前端白屏（静态资源版本不一致） | P2 | `WEB_ASSET_VERSION_MISMATCH` |
| F14 | 时区导致的统计偏差 | P2 | `STATS_TIMEZONE_DRIFT` |
| F15 | 磁盘被日志写满 | P1 | `DISK_USAGE_HIGH` |

## 7. 已知范围

- 本章是**文档交付**，不含可运行的业务系统；正文里的命令面向客户私有化部署环境，主机名、地址、桶名、库名一律通过环境变量注入（`${PG_DSN}`、`${REDIS_HOST}`、`${SITE_HOST}` 等），仓库内不含任何真实连接信息。
- 定位命令按「只读优先」编写；涉及写操作的处理步骤统一要求值班负责人确认，并在步骤内写明确认要点。
- 正文中的阈值（如 5xx 占比 2%、连接池 80%、磁盘 85%）是建议基线，客户可按自身容量评审调整；调整后需同步更新条目与索引。
