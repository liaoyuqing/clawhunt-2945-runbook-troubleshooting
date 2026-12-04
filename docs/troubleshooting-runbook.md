# 常见故障排查（运维手册 · 第 9 章）

> 适用系统：会员空间平台（会员数据中台与 CRM、知识库与 SOP 工作台、资源对接与商机流转、招商业务员工作台、微信小程序会员端、官网、管理驾驶舱、AI 辅助工具）。
> 适用版本：第一期试运行版本（Stage iv 联调与试运行）。
> 文档职责：值班工程师一线定位、值班负责人审批处置、运维负责人复盘归档。
> 结构：故障条目 F01–F15，每条固定 6 段；附录 A 为级别与角色规范，附录 B 为告警命名规范。

## 使用约定

1. **条目结构固定**：每个故障条目以二级标题 `## Fnn 名称` 开头，其后依次是 `### 现象`、`### 可能原因`、`### 定位步骤`、`### 处理步骤`、`### 验证方式`、`### 预防措施` 六段，顺序与标题不允许改名，`scripts/check_runbook.py` 按标题解析，改名即校验失败。
2. **命令标注**：章节内所有代码块都在语言标识后带一个执行性质标注，取值只有三种。
   - `{只读}`：不改变任何状态，可随时重复执行。
   - `{可逆}`：改变状态但可原样回退，回退命令与影响写在同一步骤内。
   - `{写操作}`：改变线上状态且不一定能自动回退，只允许出现在「处理步骤」中。
   定位步骤只允许出现 `{只读}` 与 `{可逆}`，杜绝排障过程中顺手改配置。
3. **变量约定**：手册不出现任何真实主机名、地址、账号、桶名与库名，连接信息一律从环境变量读取，例如 `${PG_DSN}`、`${REDIS_HOST}`、`${SITE_HOST}`、`${OSS_BUCKET}`，由值班环境注入。
4. **角色确认**：凡「处理步骤」中含 `{写操作}` 代码块的，必须由值班负责人确认后才能执行，步骤内以一行引用块标注「需值班负责人角色确认」，并写明确认要点；未标注的写操作步骤视为违规操作。级别、角色与升级路径见附录 A。
5. **告警名即检索键**：每个条目给出唯一的主告警名与若干别名，速查索引 `docs/index-by-alert.md`、`docs/index-by-alert.csv`、`data/index.json` 由 `scripts/build_index.py` 从本章解析生成，按告警名检索即可跳到条目编号。
6. **SQL 与脚本外置**：定位用的 SQL 统一放在仓库 `sql/` 目录，章节内只给调用命令，避免手册与真实查询语句出现两套版本。

## 故障条目

## F01 接口大量 502 / 504

- 问题级别：P1
- 告警名称：`API_5XX_RATE_HIGH`
- 告警别名：`API_GATEWAY_5XX`、`UPSTREAM_TIMEOUT`
- 影响范围：小程序会员端、工作台、官网的全部动态接口；静态资源不受影响
- 关联组件：网关（Nginx）、应用进程（FastAPI + Uvicorn）、PostgreSQL、Redis
- 首次响应：5 分钟内认领，15 分钟内给出初步定位，30 分钟内恢复或降级

### 现象

- 会员端页面提示「服务暂时不可用，请稍后重试」，工作台列表页转圈后报错，官网首页仍可打开。
- 告警 `API_5XX_RATE_HIGH` 触发条件：最近 5 分钟 5xx 响应占全部请求比例超过 2%，且连续 3 个采样周期成立。
- 502 与 504 的形态不同：502 表示网关连不上上游或上游提前关闭连接，通常伴随进程重启；504 表示上游在网关超时预算内没有返回，通常伴随连接池排队或慢查询。
- 健康检查接口仍返回 200，但业务接口失败，说明进程存活、处理链路的某一段被阻塞。

### 可能原因

1. 应用进程被内核 OOM 终止或正在滚动重启，端口短暂无人监听，502 集中爆发并持续数十秒。
2. 数据库连接池被占满，请求在获取连接处排队，超过网关超时预算后返回 504（与 F02 联动）。
3. 单条慢查询或全表扫描把工作进程占满，队列堆积导致整体超时（与 F03 联动）。
4. Redis 内存打满后写失败，缓存旁路退化为直查数据库，数据库压力被放大（与 F05 联动）。
5. 发布窗口内新实例未通过就绪检查即接入流量，冷启动期间请求超时。
6. 扩容后实例数变化但网关上游列表未重新加载，部分流量打到已下线实例。

### 定位步骤

**第 1 步：确认影响面是全局还是单接口。** 先取健康检查与一个关键只读接口的返回码与耗时，判断是进程整体不可用还是个别链路慢。

```bash {只读}
# 健康检查与关键接口的返回码、耗时（不会修改任何状态）
curl -sS -o /dev/null -w "healthz status=%{http_code} cost=%{time_total}" "https://${SITE_HOST}/healthz"; echo
curl -sS -o /dev/null -w "member-list status=%{http_code} cost=%{time_total}" "https://${SITE_HOST}/api/v1/members?page=1&page_size=1"; echo
```

**第 2 步：在网关侧区分 502 与 504 的占比。** 两个错误码指向完全不同的根因，先分清比例再往下查，避免南辕北辙。

```bash {只读}
# 统计最近 2000 行网关错误日志里 502 与 504 的出现次数与上游地址
grep -E ' (502|504) ' '${NGINX_LOG_DIR}/error.log' | tail -n 2000 | awk '{print $9, $10}' | sort | uniq -c | sort -rn | head -n 10
```

**第 3 步：看应用侧异常类型分布。** 定位到底是连接获取超时、数据库异常还是业务异常。

```bash {只读}
# 最近 15 分钟应用错误日志的异常类型 top 5（只读日志文件）
grep -h "ERROR" "${APP_LOG_DIR}/app.log" | tail -n 5000 | sed -E "s/^.* (TimeoutError|OperationalError|ConnectionError|HTTPException|ValidationError).*$/\1/" | grep -E "^(TimeoutError|OperationalError|ConnectionError|HTTPException|ValidationError)$" | sort | uniq -c | sort -rn | head -n 5
```

**第 4 步：确认进程是否被 OOM 终止或反复重启。** 这是 502 爆发最常见的原因，一条命令即可排除。

```bash {只读}
# 应用服务最近的重启与 OOM 记录，只看不写
systemctl status "${APP_SERVICE}" --no-pager | head -n 20
journalctl -u "${APP_SERVICE}" --since "-30 min" --no-pager | grep -iE "oom|killed|SIGKILL|Started|Stopped" | tail -n 20
```

**第 5 步：并发确认数据库侧是否已经打满。** 连接池耗尽会同时制造 504 与「数据库连接超时」异常，必须与第 3 步的异常分布对上。

```bash {只读}
# 按状态与应用名统计连接占用，只读系统视图
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-connection-usage.sql
```

判断口径：`total` 接近实例 `max_connections` 的 80%，或 `idle in transaction` 占比超过 20%，按 F02 处理；单条 SQL 的 `state` 长期为 `active` 且 `query_start` 很早，按 F03 处理。

### 处理步骤

按第 2 至 4 步的结论选择一条路径，不要同时执行多条，避免掩盖现象。

1. **502 且进程在反复重启**：先回滚最近一次发布，再看内存曲线。回滚属于线上变更。

```bash {写操作}
# 回滚到上一个发布版本（会重启应用进程，期间请求短暂失败）
bash '${DEPLOY_DIR}/release.sh' rollback --service '${APP_SERVICE}' --to previous
```

> 需值班负责人角色确认：回滚会中断当前版本的灰度流量，确认（1）上一版本镜像仍可用，（2）当前时间不在数据迁移窗口中，（3）已通知业务侧预计 2 分钟抖动。

2. **504 且连接池打满**：先摘除最耗资源的入口，再扩容工作进程，把压力从数据库上挪开。

```bash {写操作}
# 临时把报表类入口权重降为 0，并把应用工作进程数从 4 提到 8
bash "${DEPLOY_DIR}/traffic.sh" weight --route '/api/v1/reports' --weight 0
bash "${DEPLOY_DIR}/scale.sh" app --workers 8
```

> 需值班负责人角色确认：扩进程会同步抬高数据库连接占用，确认扩容后 `max_connections` 仍有 20% 余量，否则先按 F02 处理连接池再扩容。

3. **504 且定位到单条长事务**：只终止明确的阻塞会话，并记录会话号与 SQL 摘要。

```bash {写操作}
# 终止指定会话（把会话号换成第 3 步查到的 pid，先看 pg_stat_activity 再执行）
psql -X -d "${PG_DSN}" -c "SELECT pg_terminate_backend(:pid)" -v pid="${TARGET_PID}"
```

> 需值班负责人角色确认：终止会话会让该请求直接失败，确认该会话不是数据迁移或计费结算任务，并已记录 `query_start` 与语句摘要用于事后复盘。

4. **上游第三方不可用**：打开对应能力的降级开关，让主流程继续，AI 类降级细则见 F12。

```bash {写操作}
# 打开外部能力降级开关（配置中心热更新，不重启进程）
bash "${DEPLOY_DIR}/feature.sh" set ai_assist.enabled false --reason 'upstream 5xx'
```

> 需值班负责人角色确认：降级期间 AI 辅助入口对用户显示「暂不可用」，确认业务侧接受该提示文案，并记录恢复时间点。

5. **收尾**：把时间线写入值班记录，包含首次告警时间、定位结论、执行的写操作与恢复时间，供复盘与 F 系列条目迭代。

### 验证方式

- 5xx 比例回落到 0.5% 以下并稳定 10 分钟，`API_5XX_RATE_HIGH` 告警自动恢复。
- 关键接口返回码与耗时回到基线：用定位第 1 步的两条命令复查，`status=200` 且 `cost` 与近 7 天同时间段基线相差不超过 20%。
- 应用日志中 `TimeoutError`、`OperationalError` 每分钟新增数为 0。
- 数据库侧 `pg_stat_activity` 中 `idle in transaction` 会话全部释放，连接占用回落到常态区间。

### 预防措施

- 发布改为灰度加就绪探针：新实例通过 `/healthz` 与关键接口自检后才接入流量，避免冷启动超时。
- 网关上游超时预算与应用内部超时预算分级设置，内部超时短于网关超时，让应用有机会返回结构化错误而不是被网关切断。
- 连接池上限与数据库 `max_connections` 按「实例数 × 每实例池上限 ≤ 上限的 80%」核算，扩容流程里固化这条约束。
- 为 5xx 建立按错误码与按上游地址拆分的看板，缩短 502 与 504 的区分时间。
- 应用进程设置内存上限与退出码上报，OOM 事件直接进告警，不等 5xx 才发现。
## F02 数据库连接池耗尽

- 问题级别：P1
- 告警名称：`DB_POOL_SATURATED`
- 告警别名：`DB_CONN_EXHAUSTED`、`PG_CONNECTIONS_HIGH`
- 影响范围：所有需要读写数据库的接口；只读缓存命中的请求仍可返回
- 关联组件：应用进程连接池（SQLAlchemy 2 + psycopg）、PostgreSQL 16
- 首次响应：5 分钟内认领，10 分钟内确认连接来源，30 分钟内恢复

### 现象

- 接口报「服务繁忙」，日志出现连接获取超时；工作台保存按钮点击后长时间无响应，最终提示失败。
- 告警 `DB_POOL_SATURATED` 触发条件：连接池 `checkedout` 连续 3 分钟高于上限的 90%，或等待获取连接的请求数持续大于 0 超过 2 分钟。
- 数据库侧 `pg_stat_activity` 中的连接数逼近 `max_connections`，新连接被拒绝并报 `sorry, too many clients already`。
- 典型并发特征：慢接口同时变慢，但 CPU 与内存都不高，说明瓶颈在等待而非计算。

### 可能原因

1. 请求处理中开启了事务但没有及时提交或回滚，连接长期停在 `idle in transaction`（与 F03 联动）。
2. 某次发布把连接池上限调大，实例数乘以上限超过数据库 `max_connections`，扩容后反而更容易打满。
3. 报表、导出、批量导入等长任务占用连接，把在线请求挤出去。
4. 连接泄漏：异常路径上未释放会话，连接数随请求量单调上升，重启后清零。
5. 数据库侧被外部工具或复制槽占用大量连接，应用可用额度被动减少。
6. 连接池健康检查与会话回收配置不当，失效连接未被及时剔除。

### 定位步骤

**第 1 步：确认是应用侧排队还是数据库侧满员。** 两者处置方式不同，先看两边数字。

```bash {只读}
# 应用连接池的已借出、空闲、等待数（只读运行指标端点）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/pool" | head -n 40
```

```bash {只读}
# 数据库侧连接总数、按状态与应用的分布，以及上限
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-connection-usage.sql
```

判断口径：应用侧 `checkedout` 高但数据库 `total` 不高，是应用池太小或泄漏；数据库 `total` 逼近上限而应用 `checkedout` 不高，是外部连接占用，转第 4 步。

**第 2 步：找出占用连接最久的会话。** 长事务是连接耗尽的头号原因，按持续时间排序一眼可见。

```bash {只读}
# 按事务持续时长排序的前 10 个会话（只读系统视图）
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-long-transactions.sql
```

**第 3 步：区分「连接泄漏」与「瞬时高峰」。** 观察一个窗口内的连接数曲线，单调上升且重启后归零即为泄漏。

```bash {只读}
# 每 5 秒采样一次连接总数与空闲连接数，共 12 次（只读）
for i in $(seq 1 12); do psql -X -A -t -d "${PG_DSN}" -c "SELECT now(), count(*), count(*) FILTER (WHERE state = 'idle') FROM pg_stat_activity"; sleep 5; done
```

**第 4 步：确认数据库侧上限与保留连接。** 计算可用余量，判断扩容是否安全。

```bash {只读}
# 连接上限、保留给超级用户的连接数、当前使用量
psql -X -A -F '|' -d "${PG_DSN}" -c "SELECT current_setting('max_connections') AS max_conn, current_setting('superuser_reserved_connections') AS reserved, count(*) AS used FROM pg_stat_activity"
```

**第 5 步：核对应用配置与实际生效值。** 配置里写 16 而运行时有 60，是发布残留，必须对齐。

```bash {只读}
# 查看运行时环境里的连接池配置（不打印口令）
env | grep -E "^DB_POOL_(SIZE|MAX_OVERFLOW|TIMEOUT)=" | sort
```

### 处理步骤

1. **存在长事务**：终止明确阻塞的会话，释放连接。

```bash {写操作}
# 终止指定会话（先由第 2 步确认会话号）
psql -X -d "${PG_DSN}" -c "SELECT pg_terminate_backend(:pid)" -v pid="${TARGET_PID}"
```

> 需值班负责人角色确认：确认目标会话不是数据迁移、结算或备份任务；终止后对应请求会失败，需在值班记录里写明会话号、持续时间与语句摘要。

2. **连接泄漏**：滚动重启应用进程，把连接数拉回基线，同时保留现场日志用于定位泄漏点。

```bash {写操作}
# 滚动重启，逐个实例替换，避免整体不可用
bash "${DEPLOY_DIR}/release.sh" restart --service "${APP_SERVICE}" --strategy rolling
```

> 需值班负责人角色确认：滚动重启会中断每个实例上的在途请求，确认当前不在批量导入或月结窗口内，并已通知业务侧。

3. **池上限配置错误**：先把池上限调回核算值，再按需扩容，顺序不能反。

```bash {写操作}
# 把连接池上限改为核算值并热加载（不重启进程）
bash "${DEPLOY_DIR}/feature.sh" set db.pool.size 16 --reason "align with max_connections budget"
```

> 需值班负责人角色确认：调整后每实例连接数变化会影响数据库总量，确认「实例数 × 新上限 + 保留连接 ≤ max_connections 的 80%」。

4. **外部连接占用**：联系对应系统负责人释放，不在数据库侧强行清理未知来源连接。

5. **收尾**：在值班记录登记本次连接峰值、终止的会话数与配置变更项，交由运维负责人在下次容量评审中复核。

### 验证方式

- 应用池 `checkedout` 回落到上限的 50% 以下，等待队列长度为 0，持续 10 分钟。
- 数据库 `total` 低于 `max_connections` 的 70%，`idle in transaction` 会话数不超过 3。
- 关键接口 P95 耗时回到基线区间，错误日志中不再出现连接获取超时。
- 采样脚本连续 12 次的结果里连接总数不再单调上升。

### 预防措施

- 把「实例数 × 每实例池上限 ≤ max_connections 的 80%」写进扩容与发布检查单，扩容前自动校验。
- 事务边界统一由框架管理，禁用请求处理中手动开启长事务；对超过 5 秒的事务打点上报。
- 报表与导出类任务走独立只读连接池，与在线请求隔离，避免互相挤占。
- 连接池指标纳入看板，`checkedout` 与等待数设两级阈值，提前于告警发现趋势。
- 每季度做一次连接泄漏压测，验证异常路径能够释放会话。

## F03 慢查询拖垮数据库

- 问题级别：P1
- 告警名称：`DB_SLOW_QUERY`
- 告警别名：`DB_SLOW_QUERY_P95`、`PG_ACTIVE_SESSIONS_HIGH`
- 影响范围：与慢查询同表的读写接口；登录、鉴权等基础链路可能被连带拖慢
- 关联组件：PostgreSQL 16（pg_stat_statements）、应用数据访问层（SQLAlchemy 2）
- 首次响应：5 分钟内认领，20 分钟内定位到具体语句，1 小时内处置

### 现象

- 列表页翻页越来越慢，导出与统计页面长时间转圈；数据库 CPU 持续高于 80%，磁盘读 IOPS 明显上升。
- 告警 `DB_SLOW_QUERY` 触发条件：`pg_stat_statements` 中单条语句的 `mean_exec_time` 超过 500 毫秒且 `calls` 每分钟大于 10，持续 5 分钟。
- 并发特征：应用进程 CPU 不高，接口耗时却随并发线性上升，典型等待型瓶颈。
- 数据库会话列表里出现同一模板的语句长期处于 `active` 状态。

### 可能原因

1. 新增筛选条件未命中索引，执行计划退化为全表扫描，数据量增长后急剧恶化。
2. 统计信息过期，优化器估算行数严重偏低，选择了嵌套循环而非哈希连接。
3. 分页使用大偏移量（深翻页），偏移量越大扫描行数越多。
4. 关联查询缺少连接条件上的索引，或在索引列上套函数导致索引失效。
5. 软删除条件未纳入复合索引，导致每张表都要过滤大量历史行。
6. 报表类查询与在线业务共用连接池，长查询挤占在线请求。

### 定位步骤

**第 1 步：按总耗时排序找出最贵的语句。** 不看单次最慢，看「单次耗时 × 调用次数」，优先处理真正吃掉资源的那条。

```bash {只读}
# 按总执行时间排序的前 20 条语句（只读扩展视图，语句文本已截断展示）
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-slow-statements.sql
```

**第 2 步：看当前正在执行的语句与等待事件。** 抓住现场，确认瓶颈是扫描、排序还是锁等待。

```bash {只读}
# 当前处于 active 状态的会话、等待事件与已执行时长
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-active-statements.sql
```

**第 3 步：对候选语句取执行计划。** 使用 `EXPLAIN (ANALYZE, BUFFERS)` 能看到真实行数与缓冲区命中，仅 `EXPLAIN` 可能被估算误导。

```bash {只读}
# 对候选语句查看执行计划与缓冲区统计（不返回业务数据，不改数据）
psql -X -d "${PG_DSN}" -c "EXPLAIN (ANALYZE, BUFFERS, TIMING) SELECT id FROM member WHERE org_id = :org_id AND deleted_at IS NULL ORDER BY created_at DESC LIMIT 20" -v org_id="${ORG_ID}"
```

判断口径：出现 `Seq Scan` 且 `rows` 达十万级、`Buffers: read` 远大于 `hit`，即为缺索引或索引失效；出现 `Sort Method: external merge` 说明排序内存不足。

**第 4 步：确认索引是否存在且被使用。** 索引建了但没被选中，与没建是两种问题。

```bash {只读}
# 表的索引列表与各索引的扫描次数
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-index-usage.sql
```

**第 5 步：确认统计信息新鲜度。** `last_analyze` 距今超过一天且表有大量写入时，计划很可能已经失真。

```bash {只读}
# 关键表的最近一次 analyze 与 autoanalyze 时间、行数估计
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pg-table-stats.sql
```

### 处理步骤

1. **缺索引或索引失效**：先建索引，索引创建使用并发方式，避免长时间锁表。

```bash {写操作}
# 并发创建复合索引（不锁表，但会消耗 IO；可用 DROP INDEX 原样回退）
psql -X -d "${PG_DSN}" -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_member_org_created ON member (org_id, created_at DESC) WHERE deleted_at IS NULL"
```

> 需值班负责人角色确认：并发建索引在业务高峰期会显著抬高 IO，确认当前数据库 CPU 低于 60%、磁盘余量充足，并记下索引名以便回退。

2. **统计信息过期**：手动回收统计信息，让优化器重新估算。

```bash {写操作}
# 重新采集指定表的统计信息（可重复执行，无副作用）
psql -X -d "${PG_DSN}" -c "ANALYZE VERBOSE member"
```

> 需值班负责人角色确认：`ANALYZE` 会短暂占用表锁并读取样本页，确认目标表不是正在做批量导入的表。

3. **深翻页**：把偏移量分页改为基于游标的分页，应用侧发版生效。

```bash {写操作}
# 灰度发布新版本，仅对工作台列表路由生效（可回滚到上一版本）
bash "${DEPLOY_DIR}/release.sh" rollout --service "${APP_SERVICE}" --tag cursor-pagination --traffic 20
```

> 需值班负责人角色确认：新分页方式会改变接口返回字段，确认前端已兼容并已通知业务侧，回滚预案就绪。

4. **长查询挤占在线请求**：设置语句超时，让超时查询自行退出，而不是无限占用连接。

```bash {写操作}
# 为报表角色设置 30 秒语句超时（会话级设置，不影响其他会话）
psql -X -d "${PG_DSN}" -c "ALTER ROLE report_reader SET statement_timeout = '30s'"
```

> 需值班负责人角色确认：语句超时会让超时的导出任务失败，确认报表使用方已知悉并接受该上限。

5. **收尾**：把语句模板、执行计划要点与处置动作写进值班记录，交由开发在迭代内做根治（改查询或补索引）。

### 验证方式

- `pg_stat_statements` 中目标语句的 `mean_exec_time` 降到 50 毫秒以内。
- 第 3 步的 `EXPLAIN` 结果由 `Seq Scan` 变为 `Index Scan` 或 `Bitmap Index Scan`，`Buffers: read` 明显下降。
- 数据库 CPU 回落到 40% 以下，`PG_ACTIVE_SESSIONS_HIGH` 告警恢复。
- 对应接口的 P95 耗时进入基线区间，`sql/pg-index-usage.sql` 显示新索引 `idx_scan` 开始增长。

### 预防措施

- 上线前对新增查询做执行计划评审，`Seq Scan` 出现在大表上不予合入。
- 所有业务表统一携带 `org_id`、`deleted_at`，复合索引按「等值列在前、排序列在后、过滤条件进 WHERE 子句」设计。
- 报表与导出改用只读副本或独立连接池，与在线业务物理隔离。
- 开启 `auto_explain` 采样记录超过 1 秒的语句，把慢查询变成可统计的历史而非偶发事件。
- 每周复核一次慢查询榜单 Top 20，把反复出现的语句转为技术债工单。

## F04 pgvector 向量检索变慢

- 问题级别：P2
- 告警名称：`VECTOR_SEARCH_LATENCY_HIGH`
- 告警别名：`PGVECTOR_SLOW`、`KB_RETRIEVAL_SLOW`
- 影响范围：知识库检索、SOP 工作台的语义搜索、AI 辅助工具的召回环节；不影响普通列表查询
- 关联组件：PostgreSQL 16 + pgvector 0.8.7（HNSW 索引）、嵌入服务客户端、知识库入库任务
- 首次响应：15 分钟内认领，1 小时内定位，4 小时内处置

### 现象

- 知识库搜索从「秒回」变为 3 至 10 秒，AI 辅助工具的回答开始拖延，前端出现「检索中」长时间停留。
- 告警 `VECTOR_SEARCH_LATENCY_HIGH` 触发条件：向量检索接口 P95 超过 800 毫秒，连续 5 分钟。
- 数据库侧可见向量表的顺序扫描（`Seq Scan`）而非索引扫描，`pg_stat_user_tables` 中该表 `seq_scan` 快速增长。
- 部分请求直接超时，AI 工具退回「暂不可用」提示（与 F12 联动）。

### 可能原因

1. 向量表数据量增长后，HNSW 索引参数（`m`、`ef_construction`）不适配，召回需要遍历过多候选。
2. 检索时 `hnsw.ef_search` 设置过低导致召回不足，或过高导致耗时暴涨。
3. 索引未建或被删除，查询退化为全表顺序扫描并逐行计算距离。
4. 大批量入库任务与在线检索并发，写放大拖慢索引查询。
5. 向量维度或距离算子与索引定义不一致（例如索引用余弦、查询用欧氏），导致索引不可用。
6. 表膨胀严重，VACUUM 长期未运行，索引页命中率下降。

### 定位步骤

**第 1 步：确认延迟来自检索本身还是上游嵌入服务。** 先分离两段耗时，避免在数据库上做无用功。

```bash {只读}
# 嵌入服务耗时与数据库检索耗时的分段时间序列（只读指标端点）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/kb" | grep -E "embed_ms|vector_search_ms|kb_query_total" | head -n 20
```

**第 2 步：确认向量表规模与索引状态。** 索引是否存在、是否被使用，是最常见的分叉点。

```bash {只读}
# 向量表行数、索引定义与索引扫描次数
psql -X -A -F "|" -d "${PG_DSN}" -f sql/pgvector-index-status.sql
```

**第 3 步：取一次真实检索的执行计划。** 只看计划即可判断走没走索引，不必拿到最终结果。

```bash {只读}
# 用固定向量做一次检索计划分析（LIMIT 10，不修改数据）
psql -X -d "${PG_DSN}" -c "EXPLAIN (ANALYZE, BUFFERS) SELECT id, 1 - (embedding <=> (SELECT embedding FROM kb_chunk WHERE id = :probe_id)) AS score FROM kb_chunk ORDER BY embedding <=> (SELECT embedding FROM kb_chunk WHERE id = :probe_id) LIMIT 10" -v probe_id="${PROBE_CHUNK_ID}"
```

判断口径：计划中出现 `Index Scan using ..._hnsw` 为正常；出现 `Seq Scan on kb_chunk` 且 `rows` 为全表行数，说明索引不可用，转第 4 步。

**第 4 步：核对索引参数与查询参数。** 距离算子必须与索引 `ops` 一致，`ef_search` 必须与延迟预算匹配。

```bash {只读}
# 当前会话与全局的 HNSW 检索参数、索引 opclass、向量维度
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT current_setting('hnsw.ef_search') AS ef_search, (SELECT count(*) FROM kb_chunk) AS chunks, (SELECT vector_dims(embedding) FROM kb_chunk LIMIT 1) AS dims"
```

**第 5 步：确认是否有大批量入库正在运行。** 写放大是延迟尖刺的常见来源。

```bash {只读}
# 最近 30 分钟对向量表的写入量与当前活动写入会话
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT n_tup_ins, n_tup_upd, n_tup_del, seq_scan FROM pg_stat_user_tables WHERE relname = 'kb_chunk'"
```

### 处理步骤

1. **索引缺失或算子不一致**：按查询实际使用的算子重建索引，重建期间旧索引保留以便回退。

```bash {写操作}
# 并发重建 HNSW 索引（余弦距离），旧索引先改名保留，回退只需改回名字
psql -X -d "${PG_DSN}" -c "ALTER INDEX idx_kb_chunk_embedding RENAME TO idx_kb_chunk_embedding_bak"
psql -X -d "${PG_DSN}" -c "CREATE INDEX CONCURRENTLY idx_kb_chunk_embedding ON kb_chunk USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 128)"
```

> 需值班负责人角色确认：重建索引期间写入会持续消耗 IO，确认当前不在批量入库窗口、磁盘余量大于 30%，并保留旧索引至少 24 小时再删除。

2. **检索参数不当**：把 `ef_search` 调到与延迟预算匹配的值，先小步试再固定。

```bash {写操作}
# 在应用连接上设置检索参数（会话级，重连即失效，可即时回退）
psql -X -d "${PG_DSN}" -c "ALTER DATABASE member_space SET hnsw.ef_search = 64"
```

> 需值班负责人角色确认：`ef_search` 影响召回率，确认知识库抽样评测的召回指标不低于 0.9，避免为了延迟牺牲检索质量。

3. **大批量入库拖慢在线检索**：把入库任务降速或挪到低峰，写与读分离。

```bash {写操作}
# 暂停知识库入库消费（消息保留在队列，恢复后可继续）
bash "${DEPLOY_DIR}/job.sh" pause --queue kb-ingest
```

> 需值班负责人角色确认：暂停期间新上传的文档不会进入知识库，确认业务侧接受延迟，并约定恢复时间点。

4. **表膨胀**：对向量表做常规清理并更新统计信息。

```bash {写操作}
# 清理死元组并重新采集统计信息（不锁表，可重复执行）
psql -X -d "${PG_DSN}" -c "VACUUM (ANALYZE) kb_chunk"
```

> 需值班负责人角色确认：`VACUUM` 会带来额外 IO，确认当前无大批量写入，并在低峰时段执行。

5. **收尾**：记录索引参数、`ef_search` 调整值与召回评测结果，交开发评估是否需要更换索引类型或分区。

### 验证方式

- 向量检索接口 P95 降到 300 毫秒以内，`VECTOR_SEARCH_LATENCY_HIGH` 告警恢复。
- 第 3 步的 `EXPLAIN` 由 `Seq Scan` 变为 `Index Scan using idx_kb_chunk_embedding`。
- 知识库抽样评测的召回率不低于调整前的基线，且不低于 0.9。
- `pgvector-index-status.sql` 显示索引 `idx_scan` 开始增长，`seq_scan` 停止增长。

### 预防措施

- 向量表规模超过 50 万行时重新评估索引参数，写入前做一次参数压测而不是照抄默认值。
- 入库任务限速并安排在低峰窗口，禁止与在线检索共用峰值时段。
- 距离算子与索引 opclass 在建模阶段固定，数据库迁移脚本里做一致性断言。
- 建立检索质量与延迟双指标看板，任何调参都必须同时看召回与耗时。
- 每季度对知识库做一次召回评测，把评测结果与索引参数一起归档。

## F05 Redis 内存打满导致缓存写入失败

- 问题级别：P1
- 告警名称：`REDIS_MEMORY_HIGH`
- 告警别名：`CACHE_WRITE_FAILED`、`REDIS_MAXMEMORY_REACHED`
- 影响范围：会话缓存、验证码、排行榜、幂等键、部分热点查询；降级后接口变慢但不一定报错
- 关联组件：Redis 7.2（主从）、应用缓存层、会话中间件
- 首次响应：5 分钟内认领，15 分钟内确认是否触发淘汰，30 分钟内恢复

### 现象

- 用户偶发被踢出登录、验证码提示已失效；接口耗时整体抬升，数据库负载同步上涨。
- 告警 `REDIS_MEMORY_HIGH` 触发条件：`used_memory` 超过 `maxmemory` 的 85%，持续 5 分钟；或 `evicted_keys` 在 1 分钟内增长超过 1000。
- 应用日志出现 `OOM command not allowed when used memory > maxmemory`，写缓存失败。
- 读请求仍然命中，但新写入全部失败，表现为「旧数据可用、新数据不生效」。

### 可能原因

1. 大量 key 没有设置过期时间（TTL），随业务增长单调累积。
2. 缓存键设计过粗（整张列表序列化成一个 value），单键体积达数 MB。
3. 大促或批量任务写入大量临时键，缺乏容量预估与限流。
4. 淘汰策略为 `noeviction`，内存到顶后直接拒绝写入而非淘汰冷键。
5. 主从复制积压缓冲或 AOF 缓冲区占用内存，业务内存被挤占。
6. 同期新增了缓存旁路功能的缓存维度，键数量级被放大而未做容量评估。

### 定位步骤

**第 1 步：确认内存总量、上限与淘汰策略。** 这三个数决定后续所有判断。

```bash {只读}
# Redis 内存与淘汰相关指标（只读 INFO）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" INFO memory | grep -E "used_memory_human|maxmemory_human|maxmemory_policy|mem_fragmentation_ratio"
```

**第 2 步：确认是否已经在淘汰 key。** 淘汰进行中说明缓存命中率正在下降，业务侧已受影响。

```bash {只读}
# 淘汰计数、过期计数、命中率（只读 stats）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" INFO stats | grep -E "evicted_keys|expired_keys|keyspace_hits|keyspace_misses"
```

**第 3 步：找出占用内存最多的键前缀。** 按前缀聚合才能看出是哪个功能在膨胀。

```bash {只读}
# 抽样 2000 个键按前缀聚合内存占用（SCAN 只读，不阻塞主线程太久）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" --scan --pattern "*" --count 200 | head -n 2000 | awk -F: '{print $1}' | sort | uniq -c | sort -rn | head -n 15
```

**第 4 步：抽查最大的键，确认是否存在超大 value。** 单键过大既浪费内存也会拖慢网络。

```bash {只读}
# 列出内存占用最大的 10 个键（只读命令）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" --bigkeys --memkeys 2>/dev/null | head -n 30
```

**第 5 步：确认无 TTL 的键占比。** 没有过期时间的键是持续膨胀的根源。

```bash {只读}
# 抽样键中无过期时间的比例（TTL 返回 -1 表示无过期）
for k in $(redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" --scan --pattern "*" --count 100 | head -n 100); do redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" TTL "$k"; done | sort | uniq -c | sort -rn | head -n 10
```

### 处理步骤

1. **先用可回退的方式腾出空间**：清理明确的临时键（验证码、幂等键等有过期语义但未设 TTL 的键）。

```bash {写操作}
# 按前缀批量删除已过业务语义的临时键（先小批验证再扩大范围）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" --scan --pattern "otp:*" --count 200 | head -n 500 | xargs -r -n 50 redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" DEL
```

> 需值班负责人角色确认：删除键会让对应用户的验证码或幂等记录失效，确认当前不在登录高峰、且该前缀确实只存短期凭据；删除数量与时间写入值班记录。

2. **调整淘汰策略**：把 `noeviction` 改为带过期的淘汰策略，避免内存到顶即写入全失败。

```bash {写操作}
# 改为仅淘汰设置了过期时间的键（运行时可改，可随时改回）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" CONFIG SET maxmemory-policy volatile-lru
```

> 需值班负责人角色确认：淘汰策略决定哪些数据会被丢弃，确认业务能接受「有过期时间的键优先被淘汰」，且会话键已设置合理 TTL。

3. **为无 TTL 的键补过期时间**：只对确定有生命周期的键批量补 TTL，逐步收敛。

```bash {写操作}
# 为某个前缀的键批量设置 24 小时过期（分批执行，先小样本确认）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" --scan --pattern "rank:*" --count 100 | head -n 200 | while read -r k; do redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" EXPIRE "$k" 86400; done
```

> 需值班负责人角色确认：补 TTL 会让对应缓存到期后回源，确认数据库能承受回源峰值，必要时分批执行。

4. **扩容或拆分实例**：把会话、排行榜、业务缓存拆到不同实例，避免单实例内存互相挤占。

```bash {写操作}
# 提升实例内存上限（需实例规格支持，提升后立即可回退）
redis-cli -h "${REDIS_HOST}" -p "${REDIS_PORT}" CONFIG SET maxmemory 8gb
```

> 需值班负责人角色确认：提升上限前确认宿主机物理内存余量大于 30%，并同步确认主从两端配置一致，否则主从切换后配置回退。

5. **收尾**：记录内存峰值、清理的键数量、策略变更与回退方法，交运维在容量评审中调整配额。

### 验证方式

- `used_memory` 回落到 `maxmemory` 的 70% 以下并稳定 30 分钟。
- `evicted_keys` 增长停止，缓存命中率回到 90% 以上。
- 应用日志不再出现 `OOM command not allowed`，登录态异常投诉停止。
- 第 3 步的前缀聚合结果中，超大头部的绝对量明显下降。

### 预防措施

- 缓存写入统一走封装层，未显式设置 TTL 的键在测试阶段直接失败，杜绝无过期键。
- 单键体积设上限（例如 256KB），超限走对象存储放引用而非整块塞进 Redis。
- 生产禁用 `noeviction`，并在发布检查单里固化为一项断言。
- 按用途拆分实例，会话与业务缓存物理隔离，各自独立配额。
- 把 `used_memory`、命中率、淘汰数放进同一看板，随版本发布复盘容量趋势。

## F06 异步任务队列积压

- 问题级别：P2
- 告警名称：`QUEUE_BACKLOG_HIGH`
- 告警别名：`ASYNC_QUEUE_DELAY`、`WORKER_LAG_HIGH`
- 影响范围：导出、通知推送、知识库入库、AI 预处理等异步能力；在线同步接口不受直接影响
- 关联组件：消息队列（Redis Stream 或 RabbitMQ）、Celery/自建消费者、对象存储与嵌入服务
- 首次响应：15 分钟内认领，30 分钟内给出积压增速判断，2 小时内处置

### 现象

- 用户点击「导出」后长时间停留在「生成中」，订阅消息延迟数小时才收到，知识库新文档检索不到。
- 告警 `QUEUE_BACKLOG_HIGH` 触发条件：队列积压深度超过 5000 条，或最老未消费消息的年龄超过 15 分钟。
- 队列深度曲线持续上扬而非平台状，说明消费能力已低于生产速度。
- 消费者进程数正常但单条处理耗时显著上升，通常是下游依赖变慢。

### 可能原因

1. 下游依赖变慢（对象存储、嵌入服务、短信通道），单条任务耗时被拉长数倍。
2. 消费者实例数不足或进程假死，队列深度只涨不降。
3. 某类任务出现死循环重试，反复入队把队列灌满。
4. 单批任务过大（一次导出全量会员），占用消费者长时间不释放。
5. 队列分区或路由键设计不合理，所有消息压在一个分区上。
6. 消费者代码异常后未正确 ack，消息反复投递形成重复消费风暴。

### 定位步骤

**第 1 步：确认积压深度与积压增速。** 深度与增速决定这是「容量问题」还是「故障问题」。

```bash {只读}
# 各队列的深度、最老消息年龄与消费速率（只读指标端点）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/queue" | grep -E "queue_depth|oldest_message_age_seconds|consume_rate|produce_rate" | head -n 30
```

**第 2 步：确认消费者存活与并发数。** 进程在但并发为 0，是最常见的假死形态。

```bash {只读}
# 消费者进程状态、并发数与最近一次心跳时间
bash "${DEPLOY_DIR}/job.sh" status --worker all
```

**第 3 步：按任务类型拆分积压构成。** 定位是哪类任务把队列堵住，避免盲目扩容。

```bash {只读}
# 按任务名统计积压条数与平均处理耗时（只读管理接口）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/queue/breakdown?window=30m" | head -n 40
```

**第 4 步：抽查失败重试的任务。** 重试风暴会让积压自我放大，必须单独看失败率。

```bash {只读}
# 最近 30 分钟失败与重试次数 top 10 的任务名
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/queue/failures?window=30m" | head -n 40
```

**第 5 步：确认下游依赖的响应时间。** 下游慢是积压的上游原因，扩容治不了。

```bash {只读}
# 下游依赖的 P95 耗时（对象存储、嵌入服务、短信通道）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/deps" | grep -E "oss_put_ms|embed_ms|sms_send_ms" | head -n 20
```

### 处理步骤

1. **消费者不足或假死**：先扩容消费者，再处理假死进程。

```bash {写操作}
# 把消费者实例从 2 扩到 6（扩容后可按同命令回退到 2）
bash "${DEPLOY_DIR}/scale.sh" worker --replicas 6
```

> 需值班负责人角色确认：扩容会同步放大对下游的请求压力，确认下游仍有 30% 以上余量，并核对新实例的连接数与配额。

2. **重试风暴**：把失败任务转入死信队列，停止无效重试。

```bash {写操作}
# 暂停该任务的重试并把失败消息转入死信队列（可恢复）
bash "${DEPLOY_DIR}/job.sh" requeue --queue notify --to dead-letter --max-attempts 3
```

> 需值班负责人角色确认：转入死信的任务不会自动重投，确认业务侧接受这部分通知延迟，并在处置后安排人工补发。

3. **大批量任务阻塞**：降低单批规模或暂停低优先级队列，优先保障用户可感知的任务。

```bash {写操作}
# 暂停低优先级队列（导出历史归档），让通知与入库优先消费
bash "${DEPLOY_DIR}/job.sh" pause --queue archive-export
```

> 需值班负责人角色确认：暂停期间该队列任务全部延后，确认业务侧已知悉并约定恢复时间。

4. **下游变慢**：对下游调用加超时与熔断，避免消费者被单次调用拖死。

```bash {写操作}
# 打开下游熔断并设置 3 秒超时（配置中心热更新）
bash "${DEPLOY_DIR}/feature.sh" set job.downstream.timeout_ms 3000 --reason "backlog mitigation"
```

> 需值班负责人角色确认：熔断打开后失败任务会增加，确认死信队列容量与人工补发流程就绪。

5. **收尾**：记录积压峰值、处置动作与恢复耗时，交开发评估是否需要拆分队列或调整批大小。

### 验证方式

- 队列深度在 1 小时内回落到 500 以下，最老消息年龄小于 2 分钟。
- 消费速率持续大于生产速率，曲线由上扬转为下行。
- 失败重试次数回落到常态区间，死信队列不再增长。
- 抽样验证业务效果：发起一次导出能在预期时间内完成，订阅消息延迟回到分钟级。

### 预防措施

- 按业务重要性拆分队列并设置独立并发上限，避免一个批量任务拖垮全部异步能力。
- 所有任务设置最大重试次数与退避策略，超过阈值直接进入死信而不是无限重试。
- 消费者对下游调用统一设置超时、熔断与并发限流，防止单点拖死整条链路。
- 队列深度与最老消息年龄纳入看板，阈值低于告警线时提前预警。
- 每月做一次积压演练：人为制造 10 分钟积压，验证扩容与死信转移流程可用。

## F07 定时任务未执行或重复执行

- 问题级别：P2
- 告警名称：`CRON_MISSED_OR_DUPLICATED`
- 告警别名：`SCHEDULER_SKIPPED`、`CRON_DUPLICATE_RUN`
- 影响范围：日终统计、订阅消息定时推送、数据同步、清理任务；影响面取决于具体任务
- 关联组件：调度器（APScheduler 或分布式调度）、数据库锁、应用时钟与 NTP
- 首次响应：15 分钟内认领，1 小时内确认是漏跑还是重跑，当天内补数与修正

### 现象

- 每日统计报表某天缺失或数值为 0；订阅消息同一条推送两次；历史归档任务连续多天未执行。
- 告警 `CRON_MISSED_OR_DUPLICATED` 触发条件：任务在计划时间后 10 分钟仍未产生执行记录，或同一计划周期内出现 2 条以上成功记录。
- 调度面板显示任务状态为 `missed` 或 `misfire`，或出现多个实例抢同一执行窗口。
- 数据侧表现为某天分区为空、部分组织重复计数。

### 可能原因

1. 调度器实例多副本运行且缺少分布式锁，多个实例同时触发同一任务。
2. 任务执行时间超过调度间隔，下一次触发与前一次重叠。
3. 应用重启或发布恰好跨越触发时刻，`misfire_grace_time` 设置过短导致跳过。
4. 服务器时钟漂移或跨时区处理错误，触发时刻落在预期之外（与 F14 联动）。
5. 任务内部异常被吞掉，执行记录显示成功但实际未完成。
6. 分布式锁过期时间短于任务实际耗时，锁提前释放后被另一实例抢到。

### 定位步骤

**第 1 步：确认任务是否真的执行过。** 先区分「没跑」与「跑了但失败」，两者的处置方向相反。

```bash {只读}
# 指定任务最近 10 次执行记录（状态、开始时间、耗时、实例）
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT job_name, status, started_at, finished_at, EXTRACT(EPOCH FROM (finished_at - started_at)) AS cost_s, instance_id FROM job_run WHERE job_name = :job_name ORDER BY started_at DESC LIMIT 10" -v job_name="${JOB_NAME}"
```

**第 2 步：确认调度器实例数与分布式锁是否生效。** 多实例无锁是重复执行的第一嫌疑。

```bash {只读}
# 当前在线的调度器实例与各自持有的锁
bash "${DEPLOY_DIR}/job.sh" status --scheduler all
```

**第 3 步：核对触发配置与宽限时间。** `misfire_grace_time` 过短会让正常重启变成漏跑。

```bash {只读}
# 任务的 cron 表达式、时区、宽限时间与是否允许并发
bash "${DEPLOY_DIR}/job.sh" describe --job "${JOB_NAME}"
```

**第 4 步：确认服务器时钟与时区一致性。** 时钟漂移会造成「按计划跑了但落在错误日期」。

```bash {只读}
# 应用节点时钟偏移与数据库时区设置
timedatectl show -p NTPSynchronized -p TimeUSec
psql -X -A -F "|" -d "${PG_DSN}" -c "SHOW timezone"
```

**第 5 步：确认是否存在重叠执行。** 相邻两次执行时间重叠，说明任务耗时超过间隔，需要互斥或延长间隔。

```bash {只读}
# 同一任务相邻执行的时间重叠情况（只读查询）
psql -X -A -F "|" -d "${PG_DSN}" -f sql/job-overlap-check.sql -v job_name="${JOB_NAME}"
```

### 处理步骤

1. **漏跑需要补数**：补跑前先确认数据幂等，避免补出重复。

```bash {写操作}
# 手动补跑指定日期区间的任务（任务内部按幂等键覆盖写）
bash "${DEPLOY_DIR}/job.sh" run --job "${JOB_NAME}" --date "${MISSED_DATE}" --idempotent
```

> 需值班负责人角色确认：补跑会重算并覆盖当日统计，确认该任务已实现幂等、下游看板已暂停刷新，并记录补跑日期与影响组织范围。

2. **重复执行需要去重**：先停掉多余实例，再清理重复数据。

```bash {写操作}
# 把调度器实例收敛为 1 个主实例（其余转为待命，可随时恢复）
bash "${DEPLOY_DIR}/scale.sh" scheduler --replicas 1
```

> 需值班负责人角色确认：收敛实例期间若主实例故障将无人接管，确认变更窗口内有值班人员盯守，并约定恢复多副本的时间。

3. **为任务补分布式锁**：开启调度互斥，从根上消除并发执行。

```bash {写操作}
# 为该任务开启分布式锁，锁的过期时间设为任务最大耗时的 2 倍
bash "${DEPLOY_DIR}/job.sh" set --job "${JOB_NAME}" --mutex true --lock-ttl 900
```

> 需值班负责人角色确认：锁时间过长会在任务异常退出时阻塞后续执行，确认最大耗时统计准确，并知悉异常时需要人工清锁。

4. **宽限时间过短**：适度放宽，让发布窗口内的重启不再造成漏跑。

```bash {写操作}
# 把宽限时间从 60 秒调到 900 秒（配置中心热更新，可改回）
bash "${DEPLOY_DIR}/feature.sh" set scheduler.misfire_grace_seconds 900 --reason "release window tolerance"
```

> 需值班负责人角色确认：放宽宽限会让任务在延迟后仍执行，确认对时间敏感的任务（对账、推送）仍保持严格时点，不要一刀切。

5. **收尾**：在值班记录写明漏跑/重跑的时间范围、补数结果与去重影响，交开发评估是否需要改为事件驱动。

### 验证方式

- `job_run` 中该任务在下一个计划周期产生且仅产生 1 条成功记录。
- 补跑后的统计值与上游明细核对一致，抽样组织的数据总和等于明细之和。
- 调度面板显示实例数为 1 或锁生效，`job-overlap-check.sql` 不再返回重叠行。
- 连续 2 个周期观察无漏跑与重跑，告警恢复。

### 预防措施

- 调度统一使用分布式锁，锁过期时间按最大耗时动态计算，任务实现必须幂等。
- 任务执行记录落库，包含实例号、开始/结束时间与关键参数，便于事后核对。
- 发布流程避开整点触发窗口；无法避开时提前把宽限时间调大并记录。
- 对数据类任务增加「结果非空 + 总量落在合理区间」的自检，异常时告警而非静默成功。
- 每季度演练一次补跑流程，确认幂等性在真实数据上成立。

## F08 对象存储上传失败

- 问题级别：P2
- 告警名称：`OSS_UPLOAD_FAILED`
- 告警别名：`STORAGE_PUT_ERROR`、`FILE_UPLOAD_5XX`
- 影响范围：会员头像与附件、知识库文档入库、导出文件下载；已存在的文件读取不受影响
- 关联组件：对象存储客户端、应用上传服务、签名服务、网络出口
- 首次响应：15 分钟内认领，30 分钟内定位是权限、配额还是网络

### 现象

- 上传进度条走到 100% 后提示「上传失败，请重试」；知识库文档一直停在「解析中」。
- 告警 `OSS_UPLOAD_FAILED` 触发条件：上传接口 5xx 比例超过 5%，或对象存储返回码非 2xx 的比例超过 3%，持续 5 分钟。
- 应用日志出现 `AccessDenied`、`RequestTimeTooSkewed`、`QuotaExceeded` 或连接超时等明确错误码。
- 小文件可以上传、大文件失败，通常是分片或网络超时问题。

### 可能原因

1. 访问凭据过期或权限策略变更，出现 `AccessDenied` 或签名不匹配。
2. 服务器时钟偏移超过签名允许范围，出现 `RequestTimeTooSkewed`。
3. 存储桶容量或请求配额达到上限，出现配额类错误。
4. 分片上传的分片大小与并发设置不当，大文件在弱网下反复失败。
5. 网络出口受限或代理配置变更，连接对象存储域名超时。
6. 上传路径或对象键规则变更，目录前缀不存在导致写入被拒。

### 定位步骤

**第 1 步：按错误码归类失败原因。** 错误码比任何猜测都准确。

```bash {只读}
# 最近 30 分钟上传失败的错误码分布（只读日志）
grep -h "upload" "${APP_LOG_DIR}/app.log" | tail -n 5000 | grep -oE "(AccessDenied|RequestTimeTooSkewed|QuotaExceeded|NoSuchBucket|SignatureDoesNotMatch|ConnectionTimeout)" | sort | uniq -c | sort -rn
```

**第 2 步：确认凭据有效期与时钟偏移。** 两个都会以「签名」错误的形式出现，需要分别排除。

```bash {只读}
# 应用节点时钟同步状态与凭据剩余有效期（不打印凭据本身）
timedatectl show -p NTPSynchronized -p TimeUSec
bash "${DEPLOY_DIR}/secrets.sh" inspect --name oss-uploader --field expires_at
```

**第 3 步：确认存储桶配额与当前用量。** 配额打满时所有写入都会失败。

```bash {只读}
# 存储桶用量与配额（只读管理接口）
bash "${DEPLOY_DIR}/storage.sh" usage --bucket "${OSS_BUCKET}"
```

**第 4 步：做一次最小可复现的上传测试。** 用 1KB 文件排除业务逻辑，确认基础设施是否可用。

```bash {只读}
# 上传一个 1KB 测试对象到临时前缀，随后删除（可逆，不影响业务数据）
head -c 1024 /dev/urandom > /tmp/up-probe.bin && bash "${DEPLOY_DIR}/storage.sh" put --bucket "${OSS_BUCKET}" --key "probe/${PROBE_ID}.bin" --file /tmp/up-probe.bin && bash "${DEPLOY_DIR}/storage.sh" delete --bucket "${OSS_BUCKET}" --key "probe/${PROBE_ID}.bin"
```

**第 5 步：对大文件单独验证分片配置。** 小文件成功而大文件失败，问题在分片。

```bash {只读}
# 查看当前分片大小、并发数与超时配置
env | grep -E "^OSS_(PART_SIZE|CONCURRENCY|TIMEOUT)_" | sort
```

### 处理步骤

1. **凭据过期或策略变更**：轮换凭据并重启上传服务，避免使用长期凭据。

```bash {写操作}
# 轮换上传凭据并热加载（旧凭据保留 10 分钟用于在途请求）
bash "${DEPLOY_DIR}/secrets.sh" rotate --name oss-uploader --grace 600
```

> 需值班负责人角色确认：轮换会短暂造成新旧凭据并存，确认上传服务的凭据加载机制支持热更新，且已记录轮换时间用于审计。

2. **时钟偏移**：校时后再验证签名，不要在偏移状态下反复重试。

```bash {写操作}
# 触发一次强制校时（需要节点权限，影响该节点时间跳变）
sudo timedatectl set-ntp true && sudo systemctl restart systemd-timesyncd
```

> 需值班负责人角色确认：校时会造成节点时间跳变，确认该节点没有正在运行的定时任务与依赖单调时钟的逻辑，并逐个节点执行。

3. **配额打满**：先清理过期临时对象，再申请扩容。

```bash {写操作}
# 清理临时前缀下超过 7 天的对象（先 dry-run 看清单）
bash "${DEPLOY_DIR}/storage.sh" gc --bucket "${OSS_BUCKET}" --prefix "tmp/" --older-than 7d --dry-run
bash "${DEPLOY_DIR}/storage.sh" gc --bucket "${OSS_BUCKET}" --prefix "tmp/" --older-than 7d --apply
```

> 需值班负责人角色确认：批量删除不可自动回退，必须先看 dry-run 清单、确认前缀只含临时对象，并把清单归档到值班记录。

4. **大文件分片失败**：调小分片并降低并发，提升弱网成功率。

```bash {写操作}
# 把分片从 16MB 调为 8MB、并发从 8 调为 4（配置热更新，可改回）
bash "${DEPLOY_DIR}/feature.sh" set oss.part_size_mb 8 --reason "weak network retry"
bash "${DEPLOY_DIR}/feature.sh" set oss.concurrency 4 --reason "weak network retry"
```

> 需值班负责人角色确认：降低并发会拉长上传时间，确认前端超时预算同步调整，避免前端先超时而后台仍在传。

5. **收尾**：记录错误码分布、处置动作与恢复时间，把新增错误码补进本条的定位清单。

### 验证方式

- 第 4 步的最小上传测试返回成功，随后删除成功。
- 上传接口 5xx 比例降到 0.5% 以下，`OSS_UPLOAD_FAILED` 告警恢复。
- 业务侧抽样：上传一张头像、一个 50MB 附件均成功，知识库文档进入「已解析」状态。
- 错误日志中 `AccessDenied`、`RequestTimeTooSkewed` 不再新增。

### 预防措施

- 上传服务使用短期临时凭据并自动续期，禁止把长期凭据写进代码或镜像。
- 所有节点统一启用 NTP 并纳入监控，时钟偏移超过 5 秒即告警。
- 存储桶用量达到 80% 时预警，清理策略按前缀自动执行并保留操作日志。
- 大文件上传走分片加断点续传，前端与服务端超时预算统一在配置中定义。
- 上传失败自动重试带指数退避，超过次数进入死信并通知责任人。


## F09 HTTPS 证书过期

- 问题级别：P1
- 告警名称：`TLS_CERT_EXPIRING`
- 告警别名：`CERT_EXPIRED`、`HTTPS_HANDSHAKE_FAILED`
- 影响范围：全部 HTTPS 入口（官网、工作台、管理驾驶舱接口）；小程序端会直接请求失败
- 关联组件：网关证书、证书签发与自动续期任务、CDN 回源证书
- 首次响应：5 分钟内认领；到期前 30 天预警，已过期时 30 分钟内恢复

### 现象

- 浏览器提示「你的连接不是私密连接」，小程序所有请求报网络错误，接口层面表现为握手失败而非业务错误。
- 告警 `TLS_CERT_EXPIRING` 触发条件：证书剩余有效期少于 30 天；`CERT_EXPIRED` 为剩余有效期小于 0 天。
- 网关错误日志出现 `SSL_do_handshake() failed`、`certificate has expired`。
- 部分用户仍可访问（证书缓存或使用旧连接），造成「有人能用有人不能用」的假象。

### 可能原因

1. 自动续期任务失败（域名验证不通过、凭据过期、续期任务被暂停），且没有到期告警。
2. 续期成功但证书未热加载，进程仍在用旧证书。
3. CDN 回源证书与网关证书不同步，只有一层更新。
4. 证书链不完整，部分客户端校验证书链失败。
5. 多域名证书新增域名后未重新签发，新域名握手失败。
6. 服务器时钟错误导致证书被判定为「尚未生效」或「已过期」（与 F07 时钟项联动）。

### 定位步骤

**第 1 步：读取线上实际生效的证书信息。** 只看证书文件不可靠，必须看握手时真正下发的证书。

```bash {只读}
# 读取线上实际下发的证书主体、签发者与到期时间
echo | openssl s_client -connect "${SITE_HOST}:443" -servername "${SITE_HOST}" 2>/dev/null | openssl x509 -noout -subject -issuer -dates
```

**第 2 步：确认证书链是否完整。** 链不完整会让部分客户端（尤其小程序与移动端）直接失败。

```bash {只读}
# 验证证书链完整性，输出 verify 结果
echo | openssl s_client -connect "${SITE_HOST}:443" -servername "${SITE_HOST}" -verify_return_error 2>&1 | grep -E "Verify return code|verify error"
```

**第 3 步：确认自动续期任务状态。** 续期失败通常伴随域名验证失败，日志里会写清楚。

```bash {只读}
# 续期任务状态与最近一次执行结果
systemctl status "${CERT_RENEW_SERVICE}" --no-pager | head -n 20
journalctl -u "${CERT_RENEW_SERVICE}" --since "-14 days" --no-pager | grep -iE "renew|challenge|failed|error" | tail -n 30
```

**第 4 步：确认网关加载的证书路径与文件时间。** 续期成功但未重载时，文件新、进程旧。

```bash {只读}
# 网关配置中引用的证书路径及其修改时间
nginx -T 2>/dev/null | grep -E "ssl_certificate|ssl_certificate_key" | sort -u
ls -l --time-style=long-iso "${CERT_DIR}" | head -n 20
```

**第 5 步：确认 CDN 回源证书是否同步。** 两层证书不同步会表现为部分线路失败。

```bash {只读}
# 分别探测直连与经 CDN 的证书到期时间，对比是否一致
echo | openssl s_client -connect "${ORIGIN_HOST}:443" -servername "${SITE_HOST}" 2>/dev/null | openssl x509 -noout -enddate
echo | openssl s_client -connect "${CDN_HOST}:443" -servername "${SITE_HOST}" 2>/dev/null | openssl x509 -noout -enddate
```

### 处理步骤

1. **证书已过期或即将过期**：先完成签发，再热加载，两步都要留痕。

```bash {写操作}
# 强制续期并热加载网关（不中断现有连接）
bash "${DEPLOY_DIR}/cert.sh" renew --domain "${SITE_HOST}" --force
bash "${DEPLOY_DIR}/cert.sh" reload --service "${APP_SERVICE}"
```

> 需值班负责人角色确认：续期会触发域名验证并替换证书文件，确认 DNS 解析与验证路径可达、当前不在发布窗口，并记录新旧证书序列号用于审计。

2. **证书链不完整**：补齐中间证书后重新加载。

```bash {写操作}
# 把中间证书合并进 fullchain 并重载（原文件备份为 bak，可原样回退）
bash "${DEPLOY_DIR}/cert.sh" chain --domain "${SITE_HOST}" --include-intermediate
bash "${DEPLOY_DIR}/cert.sh" reload --service "${APP_SERVICE}"
```

> 需值班负责人角色确认：替换证书链会影响所有 HTTPS 连接，确认备份文件已生成、回退命令可用，并在变更后立即做一次外部验证。

3. **续期任务失败**：修复续期链路并恢复定时任务。

```bash {写操作}
# 先做一次 dry-run 验证续期链路，通过后再启用定时任务
bash "${DEPLOY_DIR}/cert.sh" renew --domain "${SITE_HOST}" --dry-run
sudo systemctl enable --now "${CERT_RENEW_TIMER}"
```

> 需值班负责人角色确认：启用定时任务会在近期自动执行续期，确认 dry-run 已通过，避免自动任务在未验证的情况下改动线上证书。

4. **多域名证书缺域名**：重新签发包含全部域名的证书并替换。

```bash {写操作}
# 用包含全部域名的清单重新签发（清单来自配置，逐项核对后再执行）
bash "${DEPLOY_DIR}/cert.sh" issue --domain "${SITE_HOST}" --extra-domains "${EXTRA_DOMAINS}"
```

> 需值班负责人角色确认：重新签发会让旧证书在切换点失效，确认所有域名解析均指向本系统、验证方式可用，并准备回退到旧证书。

5. **收尾**：记录新旧证书到期时间、序列号与重载时间，更新证书台账。

### 验证方式

- 第 1 步命令返回的 `notAfter` 比当前时间晚 60 天以上。
- 第 2 步 `Verify return code` 为 0，且链中包含中间证书。
- 浏览器与小程序均可正常访问，网关日志不再出现握手失败。
- 直连与 CDN 两条路径的证书到期时间一致。

### 预防措施

- 证书到期设置 30 天与 14 天两级告警，并同步到值班群，不只依赖邮件。
- 续期任务失败必须告警到人，避免「配置了自动续期」成为盲区。
- 续期后自动执行热加载并做一次外部握手校验，校验失败即回滚。
- 证书台账记录域名清单、签发方式、到期时间与责任人，季度复核。
- 每季度在测试域名上做一次证书过期演练，验证回退与热加载流程。


## F10 小程序登录失败（登录凭证换取会话失败）

- 问题级别：P1
- 告警名称：`WX_LOGIN_FAILED`
- 告警别名：`WX_CODE2SESSION_ERROR`、`MINIAPP_LOGIN_ERROR`
- 影响范围：微信小程序会员端全部需要登录的功能；已登录用户不受影响直到会话过期
- 关联组件：小程序登录页、后端会话服务、微信登录凭证校验接口、Redis 会话存储
- 首次响应：5 分钟内认领，15 分钟内区分平台侧与微信侧，1 小时内恢复

### 现象

- 小程序点击「微信登录」后提示「登录失败，请稍后重试」，用户反复点击均失败。
- 告警 `WX_LOGIN_FAILED` 触发条件：兑换会话接口失败率超过 10%，持续 3 分钟。
- 后端日志出现登录凭证校验调用失败、返回码非 0，或会话写入 Redis 失败。
- 部分用户成功、部分失败，通常与凭证有效期或多环境配置有关。

### 可能原因

1. 小程序 AppID 与密钥配置不一致（测试环境误用生产配置，或密钥轮换后未更新）。
2. 登录凭证 code 有效期 5 分钟，用户停留过久或重复使用同一 code 导致失效。
3. 后端到微信接口的网络不通或出口地址未加入白名单。
4. 会话写入 Redis 失败（内存打满或连接异常），表现为兑换成功但登录态建立失败（与 F05 联动）。
5. 会话键的域或前缀在多实例间不一致，导致后续请求取不到会话。
6. 微信侧接口抖动或限流，返回系统繁忙。

### 定位步骤

**第 1 步：看失败率与错误码分布。** 错误码能直接分出「配置错」「code 失效」「网络不通」三类。

```bash {只读}
# 最近 15 分钟登录兑换失败的错误码与失败阶段分布（只读日志）
grep -h "wx_login" "${APP_LOG_DIR}/app.log" | tail -n 3000 | grep -oE "errcode=[0-9-]+|stage=(code2session|session_write|profile)" | sort | uniq -c | sort -rn | head -n 20
```

**第 2 步：确认配置是否被改动。** 对比配置摘要（不打印密钥本身），排除发布带错配置。

```bash {只读}
# 比对运行中的 AppID 与配置基线的摘要，不输出密钥
bash "${DEPLOY_DIR}/secrets.sh" inspect --name wx-miniapp --field appid
bash "${DEPLOY_DIR}/secrets.sh" inspect --name wx-miniapp --field secret_fingerprint
```

**第 3 步：单独验证到微信接口的连通性。** 用受控探测请求确认网络与凭据可用。

```bash {只读}
# 探测登录凭证校验接口的连通性与响应时间（使用受控测试凭据，不打印密钥）
curl -sS -o /dev/null -w "wx_api status=%{http_code} cost=%{time_total}" "https://api.weixin.qq.com/sns/jscode2session?appid=${WX_APPID}&secret=${WX_SECRET}&js_code=${PROBE_CODE}&grant_type=authorization_code" -m 5; echo
```

**第 4 步：确认会话写入链路是否可用。** 兑换成功却登录失败，问题在会话存储。

```bash {只读}
# 会话存储的写入可用性与延迟指标（只读）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/session" | grep -E "session_write_ms|session_write_failed_total|redis_up" | head -n 10
```

**第 5 步：确认多实例配置一致。** 会话键前缀不一致会表现为「随机掉登录」。

```bash {只读}
# 各实例生效的会话键前缀与 TTL 配置
bash "${DEPLOY_DIR}/config.sh" diff --key session.prefix --key session.ttl_seconds --env production
```

### 处理步骤

1. **配置错误**：回滚配置到上一版本，恢复登录能力。

```bash {写操作}
# 回滚小程序登录相关配置到上一版本并热加载
bash "${DEPLOY_DIR}/config.sh" rollback --group wx-miniapp --to previous
```

> 需值班负责人角色确认：回滚会让登录配置回到上一版本，确认上一版本的 AppID 与当前小程序主体一致，避免回滚到已废弃配置。

2. **会话写入失败**：按 F05 处理 Redis，恢复会话写入；期间可临时放大会话 TTL 减少写入频率。

```bash {写操作}
# 临时把会话 TTL 从 2 小时调整为 12 小时，降低写入频率
bash "${DEPLOY_DIR}/feature.sh" set session.ttl_seconds 43200 --reason "redis pressure"
```

> 需值班负责人角色确认：延长 TTL 会让会话数据占用更多内存并推迟失效时间，确认 Redis 容量可承载，并在处置完成后改回原值。

3. **到微信接口不通**：切换出口线路或联系网络负责人放通，不在应用侧盲目重试。

```bash {写操作}
# 把小程序登录出口切到备用线路（可即时切回）
bash "${DEPLOY_DIR}/net.sh" egress set --service "${APP_SERVICE}" --route backup
```

> 需值班负责人角色确认：出口切换会改变源地址，确认备用线路地址已在微信侧白名单或不受白名单限制，否则切换后仍然失败。

4. **微信侧抖动**：开启登录重试与友好提示，避免用户反复点击放大压力。

```bash {写操作}
# 打开登录重试与限流保护（配置热更新，可关闭）
bash "${DEPLOY_DIR}/feature.sh" set wx.login.retry 2 --reason "upstream jitter"
```

> 需值班负责人角色确认：重试会放大对微信接口的调用量，确认重试间隔带退避且总时长不超过用户可接受范围，避免被上游限流。

5. **收尾**：记录失败时间段、影响的用户量级、错误码与处置动作，交开发补充监控。

### 验证方式

- 兑换会话接口失败率降到 1% 以下，`WX_LOGIN_FAILED` 告警恢复。
- 手工用真机小程序完成一次登录，能进入首页且会话在后续请求中保持有效。
- 登录相关错误码分布回到常态，返回码非 0 的占比低于 0.5%。
- 会话写入延迟回到 50 毫秒以内，`redis_up` 为 1。

### 预防措施

- 登录配置纳入配置中心并做环境隔离，发布时校验 AppID 与环境的对应关系。
- 前端对 code 的获取与提交做时限控制，超过 4 分钟自动重新获取，避免凭证过期。
- 登录链路设置独立的失败率看板与告警，与整体 5xx 分开观察。
- 会话键前缀与 TTL 作为启动自检项，多实例不一致时启动即失败。
- 与微信侧接口之间加超时、重试与熔断，避免上游抖动直接传导为用户不可用。


## F11 订阅消息发送失败

- 问题级别：P2
- 告警名称：`WX_SUBSCRIBE_SEND_FAILED`
- 告警别名：`SUBSCRIBE_MSG_ERROR`、`TEMPLATE_MSG_FAILED`
- 影响范围：活动通知、报名结果、续费提醒等订阅消息；站内信与短信通道不受影响
- 关联组件：订阅消息发送服务、模板配置、微信订阅消息接口、异步队列
- 首次响应：15 分钟内认领，1 小时内区分模板问题与用户授权问题，当天内恢复

### 现象

- 会员反馈「没收到通知」，管理端发送记录显示失败或长时间处于「发送中」。
- 告警 `WX_SUBSCRIBE_SEND_FAILED` 触发条件：订阅消息发送失败率超过 8%，持续 10 分钟。
- 后端日志出现微信接口返回的错误码：模板参数不合法、用户拒绝接收、调用凭据失效等。
- 批量任务集中失败与零散失败含义不同：前者多为配置或凭据问题，后者多为用户未授权。

### 可能原因

1. 模板参数与模板定义不一致（字段缺失、类型不匹配、长度超限），批量失败。
2. 用户未订阅或已取消订阅，单个用户失败，属于正常业务结果。
3. 接口调用凭据失效或被其他服务覆盖刷新，出现鉴权类错误。
4. 发送频率超过平台侧限制，被限流拒绝。
5. 跳转小程序页面路径失效，用户点击后无法到达，虽发送成功但体验失败。
6. 队列积压导致消息延迟超过订阅消息的有效期，用户收到时已无意义（与 F06 联动）。

### 定位步骤

**第 1 步：按错误码归类失败原因。** 上游返回码是最直接的判据。

```bash {只读}
# 最近 1 小时订阅消息失败的错误码分布（只读日志）
grep -h "subscribe_msg" "${APP_LOG_DIR}/app.log" | tail -n 5000 | grep -oE "errcode=[0-9]+" | sort | uniq -c | sort -rn | head -n 15
```

**第 2 步：确认模板配置与参数映射。** 模板字段改名或多一个字段都会导致整批失败。

```bash {只读}
# 当前生效的模板 ID 与字段清单（只比对配置，不打印凭据）
bash "${DEPLOY_DIR}/config.sh" show --group wx-subscribe --env production
```

**第 3 步：确认接口调用凭据状态。** 凭据被并发刷新会互相顶掉，表现为间歇性鉴权失败。

```bash {只读}
# 凭据缓存状态与最近刷新时间（只读）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/wx_token" | grep -E "token_valid|token_refresh_ago_seconds|token_refresh_failed_total"
```

**第 4 步：区分「未授权」与「系统失败」。** 未授权不是故障，不应计入告警分子。

```bash {只读}
# 统计最近 1 小时因用户未订阅而失败的条数与占比
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT status, count(*) FROM notify_log WHERE channel = 'wx_subscribe' AND created_at > now() - interval '1 hour' GROUP BY status ORDER BY count(*) DESC"
```

**第 5 步：确认发送时效是否已超期。** 延迟送达的订阅消息对用户无价值，需与积压联动判断。

```bash {只读}
# 消息从入队到发出的延迟分位数与超期条数
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (sent_at - created_at))) AS p95_delay_s, count(*) FILTER (WHERE sent_at - created_at > interval '30 minutes') AS stale_count FROM notify_log WHERE channel = 'wx_subscribe' AND created_at > now() - interval '6 hours'"
```

### 处理步骤

1. **模板参数不匹配**：修正参数映射后重发失败批次。

```bash {写操作}
# 先 dry-run 比对模板字段，再按幂等键重发失败批次（不会重复发送已成功消息）
bash "${DEPLOY_DIR}/notify.sh" template sync --group wx-subscribe --dry-run
bash "${DEPLOY_DIR}/notify.sh" resend --channel wx_subscribe --since "${FAIL_SINCE}" --idempotent
```

> 需值班负责人角色确认：重发会对同一批用户再次触达，确认幂等键覆盖已成功记录，避免用户收到重复通知；重发范围与条数写入值班记录。

2. **凭据失效**：集中刷新凭据并启用单点刷新，避免多实例互相顶掉。

```bash {写操作}
# 强制刷新接口凭据并开启单实例刷新模式（可回退为多实例模式）
bash "${DEPLOY_DIR}/wx.sh" token refresh --force
bash "${DEPLOY_DIR}/feature.sh" set wx.token.single_writer true --reason "avoid concurrent refresh"
```

> 需值班负责人角色确认：强制刷新会让旧凭据立即失效，确认队列中没有正在用旧凭据发送的任务，或已等待在途请求完成。

3. **被上游限流**：降低发送速率并分散到多个时间窗。

```bash {写操作}
# 把发送速率限制到每秒 20 条并开启退避重试
bash "${DEPLOY_DIR}/feature.sh" set wx.subscribe.rate_per_second 20 --reason "upstream throttle"
```

> 需值班负责人角色确认：降速会推迟部分用户的触达时间，确认业务侧接受延迟，且不影响时效性强的通知（如报名结果）。

4. **跳转路径失效**：修正跳转路径并抽样验证，避免「发送成功但点不开」。

```bash {写操作}
# 校验模板字段与跳转页面路径（不实际发送）
bash "${DEPLOY_DIR}/notify.sh" template validate --group wx-subscribe --page-check
```

> 需值班负责人角色确认：路径变更会影响全部后续消息，确认新路径已在小程序当前版本中存在，不能引用未发布页面。

5. **收尾**：记录失败批次范围、重发条数与最终送达率，交开发补充授权引导。

### 验证方式

- 发送失败率降到 2% 以下（剔除「用户未订阅」后低于 0.5%），告警恢复。
- 抽样 10 条记录，`notify_log` 中状态为 `sent` 且上游返回成功码。
- 真机验证：触发一次测试通知，能在小程序内收到并正确跳转。
- 延迟 P95 回到 1 分钟以内，超期条数为 0。

### 预防措施

- 模板字段映射纳入自动化测试，模板变更时先跑映射校验再发布。
- 凭据刷新统一由单实例负责并写入缓存，其他实例只读，避免并发刷新。
- 发送前校验用户订阅状态，未订阅用户不进入发送队列，减少无效调用与告警噪声。
- 订阅消息设置有效期，超期自动丢弃并记录，避免延迟送达造成误解。
- 发送成功率、延迟、未授权占比放入同一看板，按渠道分别设阈值。


## F12 AI 工具调用超时或模型服务不可用

- 问题级别：P2
- 告警名称：`AI_ASSIST_DEGRADED`
- 告警别名：`LLM_TIMEOUT`、`MODEL_SERVICE_UNAVAILABLE`
- 影响范围：仅 AI 辅助工具（摘要、改写、商机推荐、知识问答）；主业务流程不受影响，降级后入口提示「暂不可用」
- 关联组件：AI 网关、模型服务（内网或合规云）、提示词与上下文组装、异步任务队列
- 首次响应：15 分钟内认领，30 分钟内确认降级是否生效，4 小时内评估是否恢复

### 现象

- AI 辅助入口点击后长时间转圈，最终提示「暂不可用」；主流程（录入、查询、审批）正常。
- 告警 `AI_ASSIST_DEGRADED` 触发条件：模型调用超时率超过 20%，或连续 5 分钟无成功调用。
- 应用日志出现调用超时、连接被拒、上游返回 429 或 5xx。
- 队列中 AI 预处理任务堆积（与 F06 联动），但业务主链路指标平稳。

### 可能原因

1. 模型服务侧限流或容量不足，返回 429 或排队超时。
2. 单次请求上下文过大（长文档、全量历史），推理时间超出自设超时。
3. 网络链路抖动或出口策略变更，连接模型服务失败。
4. 应用侧未设置合理超时与并发上限，雪崩式重试放大上游压力。
5. 降级开关未生效或降级文案缺失，导致前端展示异常而非友好提示。
6. 模型服务版本升级后接口协议变化，返回体解析失败被当作超时处理。

### 定位步骤

**第 1 步：确认 AI 功能失败率与主流程是否受影响。** 先划清影响边界，避免把小范围降级升级为大故障。

```bash {只读}
# AI 调用成功/失败/超时计数与主流程关键指标（只读）
curl -sS "http://${APP_HOST}:${APP_PORT}/internal/metrics/ai" | grep -E "ai_call_total|ai_timeout_total|ai_error_total|ai_degraded" | head -n 20
curl -sS -o /dev/null -w "core_api status=%{http_code} cost=%{time_total}" "https://${SITE_HOST}/api/v1/members?page=1&page_size=1"; echo
```

**第 2 步：区分是网络不可达还是上游返回慢。** 两者处置完全不同。

```bash {只读}
# 探测模型服务端点的连通性与响应时间（只读探测，不发起推理）
curl -sS -o /dev/null -w "llm_endpoint status=%{http_code} connect=%{time_connect} total=%{time_total}" "${LLM_BASE_URL}/health" -m 10; echo
```

**第 3 步：查看失败请求的上下文规模。** 超长上下文是超时常见诱因，按输入长度分桶统计即可看出。

```bash {只读}
# 按输入 token 分桶统计调用量、平均耗时与超时数（只读业务日志表）
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT width_bucket(input_tokens, 500, 8000, 5) AS bucket, count(*) AS calls, round(avg(EXTRACT(EPOCH FROM (finished_at - started_at)))::numeric, 2) AS avg_s, count(*) FILTER (WHERE status = 'timeout') AS timeouts FROM ai_call_log WHERE created_at > now() - interval '2 hours' GROUP BY 1 ORDER BY 1"
```

**第 4 步：确认降级开关状态与前端表现。** 降级生效时用户应看到明确提示而非空白。

```bash {只读}
# 当前降级开关状态与前端文案版本
bash "${DEPLOY_DIR}/feature.sh" get ai_assist.enabled
bash "${DEPLOY_DIR}/feature.sh" get ai_assist.degraded_message_version
```

**第 5 步：确认是否被上游限流。** 429 与超时表现相似但根因不同，必须分开看。

```bash {只读}
# 最近 30 分钟上游返回码分布
grep -h "llm" "${APP_LOG_DIR}/app.log" | tail -n 3000 | grep -oE "status=(200|429|500|502|503|504)" | sort | uniq -c | sort -rn
```

### 处理步骤

1. **降级未生效**：立即打开降级开关，保证主流程体验。

```bash {写操作}
# 关闭 AI 辅助入口，前端展示「暂不可用」提示（配置热更新，可即时恢复）
bash "${DEPLOY_DIR}/feature.sh" set ai_assist.enabled false --reason "llm unavailable"
```

> 需值班负责人角色确认：降级会让 AI 辅助功能整体不可用，确认主流程功能未依赖 AI 结果（例如商机评分不得作为唯一判据），并已通知业务侧。

2. **超时预算不合理**：压缩上下文并收敛超时，避免单次请求长期占用连接。

```bash {写操作}
# 把单次调用超时从 60 秒收敛到 20 秒，并把上下文上限降到 4000 token
bash "${DEPLOY_DIR}/feature.sh" set ai.timeout_seconds 20 --reason "degrade gracefully"
bash "${DEPLOY_DIR}/feature.sh" set ai.max_context_tokens 4000 --reason "degrade gracefully"
```

> 需值班负责人角色确认：收敛上限会截断长文档，确认截断策略（取摘要而非直接截尾）已上线，避免输出质量隐性下降。

3. **上游限流**：降低并发并启用排队与退避，避免把上游彻底打挂。

```bash {写操作}
# 把 AI 并发从 20 降到 5 并开启指数退避重试
bash "${DEPLOY_DIR}/feature.sh" set ai.concurrency 5 --reason "upstream throttle"
bash "${DEPLOY_DIR}/feature.sh" set ai.retry.backoff exponential --reason "upstream throttle"
```

> 需值班负责人角色确认：降低并发会让排队时间变长，确认用户能看到排队提示，且异步任务不会因此超时重排导致重复执行。

4. **模型服务不可用**：切换备用模型或按规则停用非关键能力。

```bash {写操作}
# 切换到备用模型配置（保留原配置，可一键切回）
bash "${DEPLOY_DIR}/ai.sh" route set --provider backup --scope "summary,rewrite"
```

> 需值班负责人角色确认：备用模型的质量与数据合规性必须已通过评审，确认其不涉及向境外传输数据，且输出仍需二次确认。

5. **收尾**：记录降级起止时间、受影响的 AI 能力与用户提示版本，交产品评估是否需要补充说明。

### 验证方式

- 主流程接口返回码与耗时不受影响，`core_api` 探测仍为 200。
- 降级状态下前端明确展示「暂不可用」，无空白或报错弹窗，用户可继续完成主流程。
- 恢复后 AI 调用成功率回到 95% 以上，超时率低于 2%。
- `ai_call_log` 中排队失败的记录为 0，异步任务不重复执行。

### 预防措施

- AI 能力一律设计为可降级旁路，主流程不得依赖 AI 输出作为唯一判据。
- 设置上下文长度上限与超时预算，超限时按摘要策略处理而不是无限等待。
- 上游调用统一经过 AI 网关，集中实现限流、重试、熔断与用量统计。
- 备用模型与主模型同时保持可用配置，并定期做切换演练。
- 降级提示文案纳入前端版本管理，避免「空白页」被误判为前端故障（见 F13）。


## F13 工作台前端白屏（静态资源版本不一致）

- 问题级别：P2
- 告警名称：`WEB_ASSET_VERSION_MISMATCH`
- 告警别名：`FRONTEND_WHITE_SCREEN`、`CHUNK_LOAD_ERROR`
- 影响范围：工作台与管理驾驶舱前端；接口正常，用户看到空白页或加载失败
- 关联组件：静态资源托管与 CDN、前端构建产物、Service Worker、浏览器缓存策略
- 首次响应：15 分钟内认领，30 分钟内确认影响范围，2 小时内恢复

### 现象

- 打开工作台一片空白，控制台报 `Failed to fetch dynamically imported module` 或 `ChunkLoadError`。
- 告警 `WEB_ASSET_VERSION_MISMATCH` 触发条件：静态资源 404 比例超过 3%，或前端错误上报中 chunk 加载失败超过 50 次/5 分钟。
- 刷新后部分用户恢复、部分用户仍白屏，重启浏览器或清缓存后恢复，是典型的缓存与版本不一致。
- 接口请求正常返回，说明后端无故障，问题在资源层。

### 可能原因

1. 发布后旧的 chunk 文件被清理，仍持有旧入口页的浏览器按旧哈希请求资源，得到 404。
2. CDN 缓存未刷新，入口页与 chunk 版本不匹配（入口新、chunk 旧或相反）。
3. Service Worker 缓存了旧版本并在后台长期不更新。
4. 静态资源基址或部署前缀变更，导致资源路径 404。
5. 构建产物未完整上传（上传中断），部分 chunk 缺失。
6. 浏览器插件或企业代理改写脚本，导致模块加载失败（影响面通常局限于个别环境）。

### 定位步骤

**第 1 步：确认白屏是否伴随资源 404。** 这一步决定是资源问题还是脚本执行错误。

```bash {只读}
# 最近 30 分钟静态资源的 404 与 5xx 统计（只读网关日志）
grep -E "\.(js|css|woff2) " "${NGINX_LOG_DIR}/access.log" | tail -n 5000 | awk "{print \$9}" | sort | uniq -c | sort -rn | head
```

**第 2 步：核对入口页与线上资源清单是否同版本。** 入口页引用的哈希必须能在资源目录中找到。

```bash {只读}
# 取入口页引用的脚本哈希，并检查在线资源是否可访问
curl -sS "https://${SITE_HOST}/" | grep -oE "assets/index-[a-zA-Z0-9]+\.js" | sort -u
curl -sS -o /dev/null -w "entry_js status=%{http_code}\n" "https://${SITE_HOST}/assets/index-${ASSET_HASH}.js"
```

**第 3 步：确认 CDN 缓存是否已刷新。** 对比 CDN 与本源的入口页内容摘要。

```bash {只读}
# 对比 CDN 与源站入口页的摘要与缓存命中头
curl -sS -D - -o /dev/null "https://${CDN_HOST}/" | grep -iE "age|x-cache|etag"
curl -sS "https://${SITE_HOST}/" | sha256sum
curl -sS "https://${CDN_HOST}/" | sha256sum
```

**第 4 步：确认 Service Worker 版本。** 旧 Service Worker 会让用户长期停留在旧版本。

```bash {只读}
# 查看当前发布的 Service Worker 版本与缓存名单
curl -sS "https://${SITE_HOST}/sw.js" | grep -E "CACHE_VERSION|PRECACHE" | head -n 20
```

**第 5 步：确认构建产物是否完整。** 上传中断会造成部分 chunk 缺失，本地清单可以直接比对。

```bash {只读}
# 本地构建清单与线上资源目录的条目数对比（只读）
ls -1 "${BUILD_DIR}/assets" | wc -l
bash "${DEPLOY_DIR}/storage.sh" list --bucket "${OSS_BUCKET}" --prefix "assets/" | wc -l
```

### 处理步骤

1. **旧 chunk 被清理**：先保留旧版本资源，再让入口页与资源同版本生效。

```bash {写操作}
# 保留最近 3 个版本的静态资源（避免清理旧 chunk 导致旧页面白屏）
bash "${DEPLOY_DIR}/storage.sh" retain --prefix "assets/" --keep-versions 3
```

> 需值班负责人角色确认：保留策略会占用更多存储并延长旧代码在线时间，确认存储余量充足，且保留版本的已知缺陷已评估。

2. **CDN 缓存不一致**：刷新入口页与关键资源缓存。

```bash {写操作}
# 刷新入口页与资源目录的 CDN 缓存（不影响源站文件）
bash "${DEPLOY_DIR}/cdn.sh" purge --path "/" --path "/assets/" --wait
```

> 需值班负责人角色确认：刷新缓存会造成短时回源压力上升，确认源站可承受回源峰值，并在低峰执行。

3. **Service Worker 未更新**：发布新版本并强制旧客户端更新。

```bash {写操作}
# 提升 Service Worker 缓存版本并下发跳过等待指令
bash "${DEPLOY_DIR}/frontend.sh" sw bump --version "${ASSET_HASH}"
bash "${DEPLOY_DIR}/frontend.sh" sw skip-waiting --enable
```

> 需值班负责人角色确认：强制更新会让打开中的页面刷新，确认已提示用户保存未提交的表单，并避开业务高峰。

4. **构建产物缺失**：重新完整上传构建产物并校验清单。

```bash {写操作}
# 重新同步构建产物，先校验清单差异再上传
bash "${DEPLOY_DIR}/frontend.sh" sync --dir "${BUILD_DIR}" --verify-only
bash "${DEPLOY_DIR}/frontend.sh" sync --dir "${BUILD_DIR}" --upload
```

> 需值班负责人角色确认：重新上传会覆盖线上资源，确认构建目录来自对应版本的流水线产物，而不是本地未提交的改动。

5. **收尾**：记录受影响用户比例、根因与回滚点，交前端在发版流程中加入资源保留与缓存刷新。

### 验证方式

- 清理浏览器缓存后打开工作台，首页与二级页面均可正常渲染，控制台无 `ChunkLoadError`。
- 第 1 步的静态资源 404 比例回落到 0.1% 以下。
- 第 2 步入口页引用的脚本哈希全部可访问，返回码为 200。
- CDN 与源站入口页摘要一致，`age` 头显示已回源。

### 预防措施

- 静态资源保留最近 3 个版本，入口页与 chunk 同版本发布、同版本清理。
- 发布流程固定包含 CDN 刷新与资源校验两步，校验失败即中止发布。
- Service Worker 只缓存同版本资源，版本变化时主动失效旧缓存。
- 前端接入错误上报，把 chunk 加载失败作为独立指标监控。
- 每次发版记录资源哈希与回滚点，白屏时可直接定位到版本差异。


## F14 时区导致的统计偏差

- 问题级别：P2
- 告警名称：`STATS_TIMEZONE_DRIFT`
- 告警别名：`REPORT_DATE_OFFSET`、`CRON_TIMEZONE_MISMATCH`
- 影响范围：经营日报、招商漏斗、活跃度、结算类统计；不影响明细数据的原始值
- 关联组件：数据库会话时区、应用时区配置、前端展示时区、定时任务调度时区
- 首次响应：30 分钟内认领，当天内定位到具体环节并出结论

### 现象

- 日报数字与明细对不上：把明细按北京时间汇总，结果与报表相差整整 8 小时对应的量。
- 快照日期在凌晨出现错位，前一天的统计在当天凌晨 0 点至 8 点之间被重复或遗漏。
- 告警 `STATS_TIMEZONE_DRIFT` 触发条件：统计任务的产出日期与计划日期不一致，或关键指标日环比偏差超过 30% 且明细核对不平。
- 不同角色看到的日期范围不同（工作台显示 8 月 1 日，导出文件为 7 月 31 日）。

### 可能原因

1. 数据库会话时区为 UTC，而业务按本地时区切日，`created_at` 与展示日期差 8 小时。
2. 应用容器时区为 UTC，调度器按容器时间触发，导致日终任务在本地时间早上 8 点执行。
3. 统计 SQL 使用 `date_trunc` 未指定时区，按会话时区截断。
4. 前端把后端返回的 UTC 时间按本地时区再次转换，造成二次偏移。
5. 历史数据写入时混用了不同时区，导致脏数据长期存在。
6. 夏令时或跨时区组织的本地化统计未按组织时区处理。

### 定位步骤

**第 1 步：确认数据库会话时区与应用时区。** 两端不一致是绝大多数偏差的源头。

```bash {只读}
# 数据库会话时区、系统时区与当前时间
psql -X -A -F "|" -d "${PG_DSN}" -c "SHOW timezone"
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT now(), now() AT TIME ZONE 'Asia/Shanghai' AS local_now"
date "+%Y-%m-%d %H:%M:%S %Z %z"
```

**第 2 步：复算同一天的明细与报表。** 用固定时段重算一次，量化偏差到底是多少小时。

```bash {只读}
# 分别按 UTC 与本地时区汇总同一天的记录数，对比差值（只读查询）
psql -X -A -F "|" -d "${PG_DSN}" -f sql/timezone-daily-compare.sql -v day="${TARGET_DAY}"
```

**第 3 步：确认统计任务实际执行时间与产出的日期。** 执行时间偏移会让统计窗口整体错位。

```bash {只读}
# 统计任务最近 5 次的执行时间与产出日期
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT job_name, started_at, started_at AT TIME ZONE 'Asia/Shanghai' AS local_started, output_day FROM job_run WHERE job_name = 'daily_stats' ORDER BY started_at DESC LIMIT 5"
```

**第 4 步：确认接口返回的时间字段格式与时区标记。** 缺少时区标记的时间串会被前端按本地时区二次解释。

```bash {只读}
# 抽查接口返回的时间字段是否带时区标记
curl -sS "https://${SITE_HOST}/api/v1/stats/daily?day=${TARGET_DAY}" | grep -oE ""[a-z_]*(at|time)":"[^"]+"" | head -n 10
```

**第 5 步：确认前端展示层是否再次转换。** 后端已转本地时间而前端又转一次，会再偏 8 小时。

```bash {只读}
# 检查前端构建产物中的时区转换调用点（只读源码检索）
grep -rn "toLocaleString\|toLocalTime\|timezone" "${BUILD_DIR}/../src/utils" | head -n 20
```

### 处理步骤

1. **会话时区不一致**：统一数据库会话时区为业务时区，避免 SQL 层再出现隐式转换。

```bash {写操作}
# 把数据库默认会话时区改为业务时区（新连接生效，旧连接不受影响）
psql -X -d "${PG_DSN}" -c "ALTER DATABASE member_space SET timezone = 'Asia/Shanghai'"
```

> 需值班负责人角色确认：修改会话时区会影响所有新建连接的日期截断行为，确认已核对统计 SQL 与定时任务均按本地时区处理，并准备回退语句。

2. **统计任务执行时区错误**：把调度时区显式声明，不依赖容器默认时区。

```bash {写操作}
# 为日终统计任务显式声明调度时区（配置热更新）
bash "${DEPLOY_DIR}/feature.sh" set scheduler.timezone "Asia/Shanghai" --reason "align daily boundary"
```

> 需值班负责人角色确认：调整调度时区会让触发时刻整体平移，确认当天不重复执行、且下游看板与导出任务同步调整。

3. **历史脏数据**：按时间段重算并覆盖，先小范围验证再全量。

```bash {写操作}
# 按日期重算统计并覆盖写（先单日试跑，核对无误再扩大范围）
bash "${DEPLOY_DIR}/job.sh" run --job daily_stats --date "${TARGET_DAY}" --recompute
```

> 需值班负责人角色确认：重算会覆盖已发布的统计结果，确认对账口径与业务方一致、下游报表已暂停自动刷新，并保留重算前的快照用于比对。

4. **接口返回缺时区标记**：统一返回带时区的时间串，避免前端二次解释。

```bash {写操作}
# 开启接口时间字段的时区标记输出（灰度 20% 流量，可回退）
bash "${DEPLOY_DIR}/feature.sh" set api.datetime.with_offset true --reason "avoid client double convert"
```

> 需值班负责人角色确认：字段格式变化可能影响外部对接方解析，确认已通知对接方并完成兼容性评估，必要时按灰度比例逐步放开。

5. **收尾**：把偏差量、影响日期与重算范围写进值班记录，交由数据负责人在下次口径评审中固定规则。

### 验证方式

- 第 2 步的复算结果在两种时区口径下差值归零，或差值等于预期的固定偏移（并已确认口径）。
- 报表数字与明细按同一时区汇总的结果完全一致。
- 日终任务在本地时间 0 点后 10 分钟内完成，产出日期与计划一致。
- 接口返回的时间字段带时区标记，前端展示与后端一致。

### 预防措施

- 全局统一时区：数据库会话、应用容器、调度器、前端展示四处对齐，并在启动自检中校验。
- 所有时间字段存储为带时区类型，接口返回一律带偏移量，禁止裸时间串。
- 统计 SQL 显式书写时区（`AT TIME ZONE`），不依赖会话默认值。
- 每日统计产出后自动做一次「报表总和 = 明细总和」的对账，异常即告警。
- 口径变更走评审并写入数据字典，避免各模块各自解释时区。


## F15 磁盘被日志写满

- 问题级别：P1
- 告警名称：`DISK_USAGE_HIGH`
- 告警别名：`DISK_FULL`、`LOG_VOLUME_FULL`
- 影响范围：全系统；磁盘写满后数据库无法写入、应用无法写日志、上传与队列落盘全部失败
- 关联组件：系统盘与数据盘、日志轮转配置、容器日志驱动、备份与临时文件目录
- 首次响应：5 分钟内认领，15 分钟内释放空间，1 小时内定位增长源

### 现象

- 接口大面积报错，数据库报 `could not write to file`、`No space left on device`；上传全部失败。
- 告警 `DISK_USAGE_HIGH` 触发条件：磁盘使用率超过 85% 预警、超过 95% 严重告警。
- 应用日志停止增长或写入报错，容器可能被驱逐重启。
- 数据库连接仍在但写入失败，表现为「能查不能改」，容易被误判为权限问题。

### 可能原因

1. 应用日志未配置轮转，或轮转后未删除旧文件，日志目录持续增长。
2. 访问日志与错误日志级别被临时调成 debug，日志量放大数十倍。
3. 容器日志驱动未限制大小，容器重启后旧日志仍占用磁盘。
4. 数据库 WAL 或临时文件堆积（长事务、复制槽滞留、大排序）。
5. 备份文件、导出文件或上传临时文件未清理。
6. 日志被误写入数据盘，或数据目录与日志目录共用同一挂载点。

### 定位步骤

**第 1 步：确认哪个挂载点写满。** 先定位分区，再谈清理，避免清错盘。

```bash {只读}
# 各挂载点的容量与使用率（只读）
df -hT | sort -k5 -r | head -n 10
df -i | sort -k5 -r | head -n 10
```

**第 2 步：找出占用空间最大的目录。** 只看一级目录即可定位增长源，避免全盘扫描拖慢系统。

```bash {只读}
# 按一级目录统计磁盘占用并按大小排序（只读）
du -x -h -d 1 "${DATA_ROOT}" 2>/dev/null | sort -hr | head -n 15
```

**第 3 步：确认大文件的具体来源。** 文件名与修改时间能直接指认是日志、备份还是临时文件。

```bash {只读}
# 列出大于 200MB 的文件及其修改时间（只读）
find "${DATA_ROOT}" -xdev -type f -size +200M -printf "%s\t%TY-%Tm-%Td %TH:%TM\t%p\n" 2>/dev/null | sort -rn | head -n 20
```

**第 4 步：确认已被删除但仍被进程占用的文件。** 这类文件 `du` 看不到、`df` 却计入，是最常见的「清理无效」原因。

```bash {只读}
# 查找已删除但仍被进程持有句柄的文件（只读）
lsof +L1 2>/dev/null | sort -k7 -rn | head -n 20
```

**第 5 步：确认日志轮转配置是否生效。** 配置存在但未重载，等于没有。

```bash {只读}
# 日志轮转配置与最近一次轮转时间
grep -E "^(daily|weekly|rotate|maxsize|compress|missingok)" "${LOGROTATE_CONF}" | head -n 20
ls -l --time-style=long-iso "${APP_LOG_DIR}" | head -n 20
```

### 处理步骤

1. **先释放空间止血**：清理明确的过期日志，不删除当天的活动日志。

```bash {写操作}
# 删除 7 天前的已轮转压缩日志（不触碰当天日志）
find "${APP_LOG_DIR}" -xdev -type f -name "*.log.*.gz" -mtime +7 -print -delete | wc -l
```

> 需值班负责人角色确认：删除日志不可恢复，确认目标文件是已轮转的归档而非活动日志，删除清单与释放量写入值班记录，必要时先备份到归档存储。

2. **已被删除但仍被占用的文件**：让持有进程重新打开日志，而不是直接杀进程。

```bash {写操作}
# 通知应用重新打开日志文件（不中断服务）
bash "${DEPLOY_DIR}/release.sh" logrotate --service "${APP_SERVICE}" --reopen
```

> 需值班负责人角色确认：重新打开日志会造成极短的写日志中断，确认应用支持信号触发的日志重开，且当前没有正在排查的现场需要保留。

3. **日志级别被调高**：把级别改回常规，立刻降低增速。

```bash {写操作}
# 把应用日志级别从 debug 调回 info（热更新，可改回）
bash "${DEPLOY_DIR}/feature.sh" set log.level info --reason "disk pressure"
```

> 需值班负责人角色确认：降低日志级别会丢失排查细节，确认当前没有正在进行的故障定位，或已把必要日志转存到归档。

4. **容器日志未限大小**：为容器日志设置上限并重启生效。

```bash {写操作}
# 为容器日志设置单文件 100MB、最多 3 个文件的上限
bash "${DEPLOY_DIR}/runtime.sh" set-log-opt --max-size 100m --max-file 3
```

> 需值班负责人角色确认：修改日志驱动配置需要重启容器才生效，确认重启窗口与业务低峰一致，并已通知业务侧。

5. **数据库侧空间被 WAL 或临时文件占用**：先确认无长事务与滞留复制槽，再清理。

```bash {写操作}
# 清理不再需要的复制槽（先列出候选，确认后再删）
psql -X -A -F "|" -d "${PG_DSN}" -c "SELECT slot_name, active, restart_lsn FROM pg_replication_slots"
psql -X -d "${PG_DSN}" -c "SELECT pg_drop_replication_slot(:slot)" -v slot="${STALE_SLOT}"
```

> 需值班负责人角色确认：删除复制槽会让对应从库或订阅端无法继续同步，必须先确认该槽确实无人使用，并记录删除前后的 WAL 位置。

6. **收尾**：把释放量、增长源与处置动作写入值班记录，并核对容量趋势是否恢复正常。

### 验证方式

- `df -h` 显示已用率降到 70% 以下，`df -i` 的 inode 使用率同步回落。
- 第 2 步的目录占用排序中，头部目录大小明显下降且不再持续增长。
- 应用日志恢复正常写入，数据库可正常执行写入语句（用一次幂等的计数写入验证）。
- `lsof +L1` 不再列出大体积的已删除文件。

### 预防措施

- 日志统一按天轮转、压缩并保留 14 天，配置纳入镜像与配置管理，不靠手工维护。
- 数据盘与日志盘分设挂载点，日志单独配额，日志写满不拖垮数据库。
- 容器日志驱动统一设置大小与份数上限，禁止使用无上限的默认驱动。
- 磁盘使用率 85% 预警、95% 严重告警，并同时监控 inode 使用率。
- 备份与导出文件设置保留策略，超过保留期自动清理并留审计记录。


## 附录 A 问题级别与角色规范

### A.1 级别定义

| 级别 | 判据 | 响应时限 | 升级要求 |
| --- | --- | --- | --- |
| P1 | 主流程不可用，或数据写入失败、存在资损与数据错误风险 | 5 分钟认领，30 分钟内恢复或降级 | 立即通知值班负责人，30 分钟未恢复须升级到运维负责人 |
| P2 | 部分功能受损或性能明显下降，主流程可继续 | 15 分钟认领，4 小时内恢复或降级 | 1 小时未定位须通知值班负责人 |
| P3 | 无用户可感知影响，仅指标异动或单点告警 | 次工作日处理 | 记录工单即可 |

本章 15 个条目中 P1 共 6 条（F01、F02、F05、F09、F10、F15），P2 共 9 条（F03、F04、F06、F07、F08、F11、F12、F13、F14）。级别不是永久标签：同一根因在两个环境下影响面不同时，以当次实际影响面为准，并在值班记录里写明升降级理由。

### A.2 角色与职责

| 角色 | 职责 | 在本章中的边界 |
| --- | --- | --- |
| 值班工程师 | 一线认领、按条目定位、执行只读与可逆步骤 | 不得执行 `{写操作}` 代码块 |
| 值班负责人 | 审批写操作、决定降级与回滚、对外沟通 | 每条 `{写操作}` 步骤必须由其确认后方可执行 |
| 运维负责人 | 复盘、容量评审、条目迭代 | 审批涉及容量与配额调整的变更 |
| 开发负责人 | 根因修复、代码级改动 | 涉及代码变更的修复由其排期，不在值班窗口内直接改线上代码 |

### A.3 升级路径

1. 值班工程师 15 分钟内未能定位到条目中的任一「可能原因」，升级给值班负责人。
2. 值班负责人 30 分钟内未能恢复，升级给运维负责人并同步业务方。
3. 涉及数据错误、资损或个人信息风险，无论级别一律立即升级，并同步启动数据核对。

### A.4 写操作确认的落地要求

- 「处理步骤」中每个 `{写操作}` 代码块紧随其后必须有一行引用块，以「需值班负责人角色确认：」开头，并写出确认要点，缺一即视为流程违规。
- 确认需留痕：值班记录写明确认人、确认时间、执行命令摘要与执行结果，不接受口头确认。
- 同一故障连续执行两次以上写操作时，第二次起须重新确认，不得沿用上一次的确认。
- 「定位步骤」中只允许 `{只读}` 与 `{可逆}`，出现 `{写操作}` 即视为流程违规（由校验脚本断言）。

## 附录 B 告警命名规范

### B.1 命名结构

告警名统一采用「组件或领域 + 指标或现象」的大写加下划线形式，例如 `DB_POOL_SATURATED`、`REDIS_MEMORY_HIGH`、`WX_LOGIN_FAILED`。不使用中文、空格、连字符与缩写歧义词。

### B.2 索引键规则

- 每个条目有且只有一个**主告警名**，写在条目的「告警名称」字段里，是索引表的首选检索键。
- 每个条目可以有若干**别名**，用于同一现象在不同监控系统里的历史叫法，检索时同样命中该条目。
- 主告警名与别名在全部条目之间不允许重复，校验脚本会检查这一点，重复即失败。
- 检索大小写不敏感：索引生成时同时保留原样与全小写两份键，便于值班时随手输入。

### B.3 新增条目的流程

1. 在 `docs/troubleshooting-runbook.md` 的「故障条目」区末尾按既有结构追加 `## Fnn 名称` 段落。
2. 条目编号连续且不重复，6 个三级标题必须齐全且顺序固定。
3. 运行 `python scripts/build_index.py` 重新生成索引，再运行 `python scripts/check_runbook.py` 校验全部约束。
4. 两条命令都返回 0 才算条目可用；校验失败时按输出里的条号回改，不要手改生成的索引文件。

## 附录 C 与其他章节的衔接

| 本文条目 | 关联条目 | 衔接说明 |
| --- | --- | --- |
| F01 接口 502 / 504 | F02、F03、F05 | 502 多为进程与连接问题，504 多为排队与慢查询，处置前先分清比例 |
| F02 连接池耗尽 | F03 | 长事务是连接耗尽与慢查询的共同根因，处置时可一并排查 |
| F04 向量检索变慢 | F12 | 检索变慢会让 AI 工具超时，降级开关在 F12 中定义 |
| F06 队列积压 | F07、F08、F11 | 积压常由下游变慢引起，检查顺序为下游 → 队列 → 消费者 |
| F09 证书过期 | F07 | 时钟漂移既会让定时任务错时，也会让证书校验异常 |
| F12 AI 降级 | F13 | AI 降级需有明确文案，否则会被误判为前端白屏 |
| F14 时区偏差 | F07 | 统计偏差与定时任务触发时区是同一类问题的两个面 |

以上衔接用于缩短定位路径，不替代条目内的定位步骤；跨条目处置时仍需逐条完成确认流程。

