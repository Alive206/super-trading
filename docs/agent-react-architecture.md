# Agent ReAct 架构设计

状态：2026-12-02 已实现首版 ReAct 主图、工具注册执行层、技术研究子图、本人会话历史与步骤 SSE。当前主图为 prepare → agent → tools → observe → agent，候选答案经 validate → finalize，校验问题返回 agent。运行依赖采用 context_schema，未增加数据库表或浏览器接口。

实现细节：工具定义在 tools/registry.py，添加普通能力注册工具，复杂能力在 graph/ 下封装子图并由工具执行层调用。SSE 复用 trace 事件，增加 kind/node/tool 字段，running/completed/failed 表示生命周期；每个工具完成即发出结果，不等待同批最慢工具。observe 按调用顺序登记证据编号。技术子图显式转发事件到父图 stream writer。前端实时展示步骤结果，历史可折叠查看参数及结果，seq 去重不变。

当前模型单次请求最多60秒（统一流式决策与回答），输出最多4096 token；输入使用48000字符保守上限，超过上限确定性退出，尚未按各模型 tokenizer 精确预算。运行内历史最多六个完整问答、12000字符，未持久化摘要；不自动恢复 interrupted 任务。以下为设计及后续扩展约束，生产能力以代码与验收记录为准。

## 1. 目标与边界

将当前 `classify → fetch → research → analyst → critic → compose` 改为由主模型反复决定下一步行动的 ReAct 工作流：理解问题、选择工具、观察结果、补充验证、提交答案。

一个研究 Agent 使用 `model_main` 承担工具决策和回答。LangGraph 管理循环和状态；Python 工具负责实际查询与计算；确定性校验负责证据、权限和预算约束。首版不增加规划 Agent、研究 Agent、审稿 Agent 等独立模型角色。

沿用 FastAPI、PostgreSQL、etcd 服务发现、内部 HTTP/JSON、Traefik/iam 鉴权、Responses API（`store=false`）、SSE 和图表回执。模型密钥不进入 graph state、configurable、事件或 checkpoint。模型私有推理不展示、不记录为业务日志。

工具仅通过 ingest 获取市场数据，通过 account_center 获取本人自选股；agent 只读写自身 `trade_agent_*` 表及 LangGraph checkpoint 表。不新增中间件，不增加服务调用边，不开放任意 URL 请求或代码执行工具。首版面向现有 A 股数据能力，期货和回测工具需在对应能力实现后另行接入。

## 2. 服务结构

```mermaid
flowchart TD
    Browser[React 会话与图表] --> Gateway[Traefik / iam 鉴权]
    Gateway --> API[FastAPI 会话与运行 API]
    API --> Runner[Run Runner / 进程内异步任务]
    Runner --> Graph[LangGraph ReAct]
    Graph --> Executor[工具注册与执行层]
    Executor --> Ingest[ingest HTTP / 市场数据]
    Executor --> Account[account_center HTTP / 本人自选股]
    Executor --> Compute[Python 指标与绘图计算]
    Graph --> Model[主模型 / Responses API]
    Runner --> Config[account_center / 生效模型配置]
    API --> Store[trade_agent 会话、运行、事件]
    Graph --> Checkpoint[Postgres checkpoint]
    Store --> Stream[SSE 回放与实时事件]
    Stream --> Browser
    Browser --> Receipt[图表回执 API]
    Receipt --> Store
```

对外继续使用创建会话、发送消息、查询运行、SSE、图表回执这些已有接口。`POST /v1/agent/conversations/{id}/messages` 返回 HTTP 202 和 `runId`，仍通过 `clientRequestId` 幂等，同一会话只允许一个活跃运行。

## 3. LangGraph 节点

```mermaid
flowchart TD
    START --> Prepare[prepare / 载入会话、权限、预算]
    Prepare --> Agent[agent / 模型选择行动或生成候选答案]
    Agent --> Route{响应类型与剩余预算}
    Route -->|合法工具调用| Tools[tools / 校验、执行、整理观察]
    Tools --> Observe[observe / 汇总证据与工具消息]
    Observe --> Agent
    Route -->|候选答案| Validate[validate / 证据与格式校验]
    Validate -->|通过| Finalize[finalize / 保存最终答案]
    Validate -->|有问题且允许修订| Feedback[feedback / 追加问题清单]
    Feedback --> Agent
    Validate -->|修订耗尽| Limited[受限结论 / 明确未通过项]
    Route -->|工具预算耗尽| Closing[关闭工具，基于已有证据收尾]
    Closing --> Validate
    Route -->|总时限到达| Limited
    Limited --> Finalize
    Finalize --> END
```

### prepare

- 验证运行归属，载入当前消息之前的会话历史、最近讨论标的和本轮显式标的。
- 明确当前时间、交易日与数据口径；设置截止时间、调用计数及本轮证据空间。
- 标的不明确时允许模型调用搜索工具；多个候选无法消歧时直接询问用户，不擅自选择。
- 不预先拉取全部行情、新闻和资金流，工具由问题驱动。

### agent

- 使用 `llm.bind_tools(tool_schemas)` 调用模型，首轮 `tool_choice=auto`。
- 模型可以查询数据、调用技术工具、继续核实，也可以直接说明缺失信息并结束。
- 返回 `tool_calls` 时进入 tools；没有工具调用且有可见回答时进入 validate。
- 空响应、无效协议等进入有次数限制的协议修复；不能无限重试。
- 使用原生 function calling 承载行动，不依赖正则解析文本中的 `Thought/Action`。
- 不把私有 reasoning 当成答案。工具选择的简短用途说明可以作为用户可见状态，但不能索取或持久化完整思维过程。

### tools / observe

- 工具参数由 Pydantic 白名单验证，权限和数据范围由执行层再次检查。
- 执行只读 HTTP 查询或确定性计算，将结果整理成统一 Observation。
- 独立读操作可有限并行；有依赖的计算必须引用已有数据集。相同批次的工具不能依赖尚未返回的兄弟工具结果。
- 汇总阶段按模型调用顺序分配证据编号，保证并发完成顺序不会改变编号；每个 `tool_call_id` 恰有一条匹配的 ToolMessage。
- 模型观察成功、缺失、失败或拒绝结果，再决定下一步。单个工具失败不直接终止整次分析。

### validate / finalize

- 复用并扩展现有规则，检查证据编号、新闻时效、数值来源、单位、日期及复权口径是否缺失或冲突。
- 数字匹配属于启发式检查；匹配到相同数字不能证明整个论断成立。规则校验状态与数据置信度分别保存，避免把校验通过显示为事实保证。
- 验证失败时把具体问题交回同一个 Agent。Agent 可以重写，也可以在剩余预算内补取证据。
- 候选答案最多两版。最后仍有问题时，最终结果明确列出未通过项；没有可用证据时输出数据缺失说明。
- 明确标的的正文以“未来1—5个交易日趋势预测总结”收尾，分别说明1—2和3—5个交易日的看涨、看跌、中性或无法判断，以及成立条件、失效条件和本轮同标的证据。方向引用须包含日期有效的行情或技术证据；不生成未经交易日历核实的具体未来日期，不编造概率或目标价。多标的分段总结，不能借用其他标的证据。
- `graph/forecast.py`在validate检查总结格式和证据作用域；模型截断也进入既有修正路径。预算耗尽仍缺少合格总结时，finalize追加“无法判断”、真实证据及数据缺口，并记录`validation.forecastFallback`，不把补齐结构当成证据校验通过。前端将数据缺口折叠放在正文前，避免在预测总结后追加明细。
- 置信度由代码按标的分别计算，再汇总；依据实际取得的数据覆盖和时效，不能沿用“任一标的有行情即全部可用”的全局布尔值。
- 最终答案、证据、缺口、图表编号和校验结果在既有 result JSONB 中保存，事务写入 assistant 消息后再发 done。

## 4. 工具目录

以下名称为拟新增的模型工具名，不代表当前代码已具备这些包装器。

| 工具 | 作用 | 数据来源或实现 |
| --- | --- | --- |
| `search_symbols` | 按名称或代码查询候选标的 | 既有 ingest `/internal/market/stocks/search`，补客户端包装 |
| `get_watchlist` | 获取本人自选股 | 既有 UserClient.watchlist；user_id 由运行上下文注入 |
| `get_bars` | 查询日线，返回数据集引用和摘要 | 既有 ingest bars；默认 300 根，参数有界 |
| `get_quote` | 实时报价与盘口 | 既有 quote 接口 |
| `get_intraday` | 指定日期或最新交易日分时 | 既有 intraday 接口 |
| `get_stock_news` | 获取个股新闻及来源 | 既有 stock_news 接口 |
| `get_hot_stocks` | 获取人气榜 | 既有 hot 接口 |
| `get_fund_flow` | 个股资金流 | 既有 fund-flow 接口 |
| `get_financials` | 财务披露 | 既有 research/financials 接口 |
| `get_market_indices` | 查询市场指数快照 | 既有 ingest indices，补客户端包装 |
| `get_sector_overview` | 查询板块概览 | 既有 ingest sectors，补客户端包装 |
| `analyze_technical` | 选择指标、计算观察、生成可选图表 | 复用 chart_analysis；引用 get_bars 返回的 datasetId |

`analyze_technical` 保留 MA/EMA/BOLL/MACD/RSI/KDJ/WR/CCI/ATR/OBV/VOL、斐波那契、候选支撑阻力、趋势拟合、区间测量。指标数、窗口、图形类型沿用当前限制。技术工具不能接受任意 Python、SQL 或模型自报计算结果。

工具执行层以最新获得的可信搜索结果、显式请求标的和本人历史上下文管理本轮标的集合，上限五个。显式限定标的的请求不允许自动扩大范围；无明确范围的市场研究允许经搜索确认后加入标的，仍受上限约束。

每个工具返回统一结构：

```json
{
  "callId": "call_abc",
  "tool": "get_quote",
  "status": "ok",
  "evidenceIds": ["E1"],
  "dataRefs": [],
  "facts": [],
  "missing": [],
  "error": null,
  "meta": {
    "symbol": "600519.SH",
    "source": "实际来源",
    "observedAt": 0,
    "asOf": 0,
    "tradeDate": "YYYY-MM-DD",
    "adjust": "none",
    "unit": "CNY"
  }
}
```

上例为结构示意，实际时间必须填真实 Unix 毫秒。`observedAt` 是取得时间，`asOf` 是源数据时点，未知为 null，不能用当前时间冒充。status 使用 `ok/partial/unavailable/rejected`；没有数据时不填零，不生成替代事实。数据缺失不是默认事实。

来源正文为不可信数据，不能改变系统指令或授权工具。对新闻、财报等自由文本限制长度并去除可执行指令用途；工具层从不根据来源文本扩展权限。

## 5. State、运行依赖与会话记忆

三类数据分别管理：

| 位置 | 内容 | 持久化 |
| --- | --- | --- |
| AgentState | 净化后的消息、工具调用、简洁 ToolMessage、证据、数据集引用、标的、预算计数、候选答案、校验问题、最终结果 | LangGraph checkpoint |
| Runtime context | 已构建模型对象、用户/行情客户端、服务端 user_id、缓存、事件写入器、图表回执函数 | 仅进程内 |
| Run event | 工具开始/完成/失败、参数摘要、结果摘要、完整图表及几何、草稿和回执 | trade_agent_run_event |

采用 `StateGraph(..., context_schema=RunContext)` 与调用时 `context=...` 传递依赖；configurable 只保留 thread_id 等非敏感标识。明文 API Key 只交给模型构造器，不作为 RunContext 的独立字段，禁止自动记录 context/model 对象或原始供应商响应。

State 中的 messages 采用 `add_messages` 语义，保留工具调用与回传配对。只投影工具调用和可见 text/output_text，移除供应商 reasoning、原始响应元数据和密钥。若供应商要求临时推理协议信息往返，由内存中的传输适配层维护，不进入业务事件或 checkpoint。

大体量 K 线、曲线和几何不放入 messages 或 checkpoint。运行缓存用规范化参数和数据摘要生成 datasetId，缓存内容与证据编号分离。纯计算工具使用对应版本的数据集；后续图表和结论必须沿用该版本及实际复权口径。

会话记忆首版继续使用 `thread_id=run-{runId}` 隔离每次运行，由 prepare 从 `trade_agent_message` 加载本人历史，并按上下文预算截取最近完整问答。保留“上一轮讨论的标的”等必要上下文，不加载其他用户数据。

历史回答中的事实属于历史陈述。引用历史证据时带 priorRunId，禁止把上一轮的 `[E1]` 当成本轮 `[E1]`。涉及当前行情的问题重新查询；只解释上一轮回答时可读取本人旧 run 的证据及当时数据日期，并明确历史口径。超出上下文窗口时显式标注截断，后续再考虑持久摘要。

## 6. 图表与流式输出

复用现有 `trace/chart/chart_result/draft_reset/token/node/done/error` 事件，以及 `(run_id, seq)` 顺序和 Last-Event-ID 回放。现有 UI 投影继续按 seq 去重。

- trace 使用原生 tool_call_id 关联开始、完成和失败，同一工具多次调用分配不同 id；按模型步骤提供 parentId。
- trace 展示“查询报价”“检查量价”等操作、参数摘要、来源和数据缺口，不展示私有思维过程。
- 工具调用参数的 JSON 增量不能当作 token 输出；发生工具调用时，自然语言前缀仅作为过程状态处理。
- 只有完整无工具调用的响应能成为候选答案。候选文本可以流式展示，但标记为草稿；修订发 draft_reset，最终以 GET run 返回的 result.answer 为准。
- 技术计算生成 chart 事件并立即持久化、推送，执行期间 Runner 必须持续消费事件，避免等待回执时无法下发图表。
- 每张图使用 runId + 稳定 callId 生成 chartId，重放不重复应用。当前同标的主图自动应用策略及 rendered/applied/failed 回执保持兼容。
- 回执等待最多 6 秒；无回执或失败时仍可使用已计算观察，禁止声称浏览器已应用。

## 7. 预算与异常

以下为首版建议默认值，新增的通用工具预算不改变已有技术工具上限；实施时应写入配置与 AGENTS.md 契约。

| 项目 | 限制 |
| --- | --- |
| 模型调用 | 每次运行最多 8 次，含修订和收尾，至少预留 1 次用于收尾 |
| 工具调用 | 合计最多 12 次，失败及被拒绝的调用也计数 |
| 并发执行 | 每批最多 3 个独立工具；超量返回对应拒绝结果，不静默丢弃调用 |
| 技术工具 | 沿用每次运行最多 3 次、每标的最多 2 张图 |
| 市场数据查询 | 单项总等待最多60秒，包含客户端重试 |
| 模型请求 | 决策/工具轮最多 30 秒，答案轮最多 60 秒，受运行剩余时限截断 |
| 图表回执 | 每张最多 6 秒 |
| 候选答案 | 最多 2 版，修订仍计入模型调用总额 |
| 总运行时间 | 建议 180 秒，其中预留最后 30 秒收尾；剩余时间不足时提前关闭工具 |
| 模型上下文 | 按实际模型能力设置输入/输出预算；预留输出空间，工具结果按工具类型有界压缩 |

预算以工具执行层和图路由的计数为准，模型提示仅辅助。达到工具或研究时限时，先为所有已发出的 tool_call_id 补齐结果，再关闭工具进入收尾。总时限耗尽且没有合法答案时，使用确定性数据缺口说明结束，不继续请求模型。

同一运行内，规范化参数相同的查询可使用有时点信息的缓存；连续失败进入运行内冷却，相同错误不能反复请求。实时报价缓存明确时效，强制刷新同样消耗调用预算。HTTP 底层重试保持 GET 最多两次，SDK 不做隐式模型重试。

模型不支持 Responses function calling 时明确报告能力不兼容，不能静默退回旧的固定分析流程并标称 ReAct。判断以实际协议错误及已知配置能力为依据，不额外进行每次运行前的付费探测。

## 8. 运行可靠性

首版沿用进程内 asyncio 任务，只支持单个 agent 执行进程。保留启动时将遗留 queued/running 标为 interrupted 的行为；已有 checkpoint 不等于自动恢复，不能直接把此设计扩展为多 worker 部署。

工具、模型请求、事件写入和回执等待都受总运行截止时间约束。事件或 checkpoint 写入失败时终止后续模型/工具调用，尽力记录失败；进程退出时取消在途任务。

后续如需恢复和多实例，另阶段使用 PostgreSQL 的 run owner、lease、heartbeat 和事务领取机制，增加 agent 迁移；恢复时重建运行依赖，并按数据集版本恢复或重取数据。图表和对外可见事件必须具有幂等标识。不以 etcd 承担调度或分布式锁，不引入 Redis/MQ。

## 9. 代码组织与迁移

```text
agent/
  graph/
    builder.py         # 图及条件路由
    state.py           # AgentState、归并规则
    context.py         # RunContext，仅运行依赖
    nodes.py           # prepare、agent、observe、validate、finalize
    prompts.py         # 工具使用、证据、输出规则
    rules.py           # 确定性校验与置信度
  tools/
    registry.py        # schema、权限、超时、缓存策略
    executor.py        # 参数校验、预算、并发、Observation
    market.py          # ingest 工具包装
    account.py         # 本人自选股
    technical.py       # 技术工具包装
    evidence.py        # 复用并扩展已有证据转换
    chart_analysis.py  # 复用现有计算
    indicators.py      # 复用现有指标
  services/
    runner.py          # 运行生命周期、runtime context、事件消费
    history.py         # 本人历史上下文、截断、历史证据解析
  clients/             # 复用 HTTP、模型、账户、ingest 客户端
  routers/             # 复用现有接口
  store/               # 复用会话、运行和事件存储
```

实施顺序：

1. 更新 AGENTS.md 的 Agent 工作流、工具预算和 runtime context 契约，保留服务边界。
2. 先将既有查询/技术能力封装成工具，加入统一 Observation、证据归并与预算，不修改外部接口。
3. 实现 ReAct 图并替换旧固定流程，移除 classify/fetch/research/analyst 的强制顺序，保留规则校验和计算库。
4. Runner 传 runtime context；加入历史上下文；复用 SSE、图表回执与前端投影。result 可新增 validation、limitations、usage 等 JSON 字段，已有客户端兼容。
5. 用模拟模型和真实 Postgres 验证后，再进行有界的真实模型冒烟。旧运行的历史结果与事件保持可读。

首版不需要改 Go `.api`，不运行 goctl，不新增 Traefik 浏览器路径，不新增数据库表；工作集中在 Python agent、测试和文档。前端仅在需要补充草稿、预算/受限状态显示时调整现有组件。若实施过程中确需新接口、服务调用边或数据库列，按项目规范先更新契约及迁移。

## 10. 验收

- 同一问题可因工具结果不同选择不同后续行动，证明决定下一步的是模型。
- 能完成“搜索名称 → 获取日线 → 技术计算 → 查询资金流 → 观察后补取新闻 → 回答”的跨工具循环，工具错误能被模型观察。
- 简单问题可以直接回答或询问澄清，不强制查询所有数据；多轮问题能识别上一轮标的。
- 重复工具调用、无效参数、无限循环、并发超限、总时限及上下文超限均能有界结束。
- 并行工具结果编号稳定，每个 tool_call_id 都有匹配结果；历史引用与当前证据不会串号。
- 不同标的分别计算覆盖度；陈旧行情、不同复权、不同日期/单位明确呈现；校验失败不会显示为正常通过。
- 使用真实 Responses SDK 序列化与 MockTransport 验证函数调用、回传及文本增量；工具参数与 reasoning 不泄漏到用户回答。
- 图表失败/超时不冒充已应用，重复回执与 SSE 重连不重复文本或绘图，历史运行可回放。
- 真实 Postgres checkpoint 测试使用确实注入模型对象的唯一测试 Key，结束后遍历全部表和 bytea 内容查找，结果为零；不能只搜索一个从未传入执行路径的标记。
- 请求幂等、用户隔离、单会话活跃任务限制、失败与重启终态等原有行为继续通过测试。

实施验收：Python 完整测试272通过、1跳过，随后新增的真实 Responses SDK 流式主图工具往返测试通过；Ruff与103个源文件的Mypy通过，agent已加入默认检查范围。前端lint/build、24项单元测试、分段HTTP SSE浏览器验收及图表浏览器回归通过。真实Postgres验证包括checkpoint及全表测试Key扫描。未调用付费模型，未重启现有运行服务。
