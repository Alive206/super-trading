# 自然语言策略、每日分析与通知设计

状态：2026-12-02，已按审阅后的方向实现首版。自然语言编译、规则评估、每日调度、报告、站内SSE、邮箱验证/登录和邮件outbox已接通；本地SMTP尚未配置，未进行真实邮件投递。下文保留完整设计，具体首版范围见本节。

2026-12-07 更新：用户确认采用“只描述目标，自动补齐参数，预览后确认启用”。近一个月默认20交易日；上涨趋势默认收盘价>MA20且MA5>MA20；最强默认窗口涨幅降序前5只。默认参数保存在definition.assumptions并在预览/详情显示，可通过改描述重新生成。明确指定的额外条件不能被模板忽略，仅不支持的精确能力或矛盾条件需要简短澄清。执行时间和通知默认折叠，显示交易日16:00站内通知的摘要，可展开调整。

新增universe.type=market和selection（metric=return、window、top≤5）。全市场筛选默认不复权并提示除权可能影响涨幅；用户明确指定前复权时仅纳入完整因子的股票。ingest内部POST /internal/market/screen接收Pydantic规则及日期，只读trade_market_*，不经浏览器路由。逐200只通过索引批量读最多130根日线，代码执行确定性条件和Decimal涨幅排名，最多返回5只供agent研究；完整扫描受58秒取源预算约束。停牌、日期缺失、样本不足、因子缺失等分项统计；不以少量覆盖声称全市场排名。筛选结果/覆盖/日期/实际口径在策略执行记录冻结，后续模型不得覆盖。无符合项仍保存结果，有覆盖不足则标记limited。

共享规则和Bar类型已提取到shared/strategy_rules.py与shared/market_types.py，agent原模块保留兼容导出；ingest不依赖agent模块。已有JSONB规则向后兼容，无新增迁移、Go.api或浏览器路由。模型无需参与的月度趋势标准目标可直接用可见默认方案生成，不必配置模型后才能预览；详细分析仍使用本人有效模型配置。

首版实现范围：A股、前复权日线、SMA均线、量价比较、穿越、AND/OR条件；固定标的或本人自选股最多5只。默认交易日16:00，用户可改为每天及16:00以后的时间。后台最多两个工作任务，与交互运行共享现有预算，交互任务在领取新后台任务前优先。生成图实际节点为parse_intent → resolve_symbols → compile_validate（最多两次修正），澄清由前端补充原文后重新生成。

运行记录保留版本、逐条件数值、数据日期；日线未就绪在30分钟内每分钟重查，未知交易日历阻塞。后台技术图不等待浏览器回执。通知默认每次完成，可仅条件满足；数据不足和失败仍作为异常通知。邮件有最多5次/24小时上限，换绑或关闭通知时取消旧投递。验证邮件token摘要用于消费，加密token仅保留至发送成功，原始token不落明文。

当前生成页面按1.5秒查询持久化草稿状态，后端同时提供草稿SSE进度；站内通知使用全局SSE并在断线时降级刷新。执行历史和策略列表支持分页。SMTP未配置时可使用用户名注册和站内通知；选填邮箱注册、绑定邮箱与邮件策略会明确提示邮件服务未配置。

### 本次工程记录

- `.api`：修改 `api/account_center/account.api`、`api/iam/auth.api`，新增并import `api/account_center/profile.api`。
- 生成命令：两个服务分别执行 `goctl api format --dir api/<service>`、`goctl api validate --api api/<service>/<main>.api`；执行 `goctl api go --api api/account_center/account_center.api --dir services/account_center --style gozero` 与 `goctl api go --api api/iam/iam.api --dir services/iam --style gozero`。types、routes仅由goctl生成。
- 在生成的 register/verifyCredential/login 及 profile 下 getProfile/notificationContact/setEmail/resendEmail/verifyEmail logic 中补业务逻辑，验证邮件事务与outbox在 profile/email.go。handler保持生成骨架。
- 路由表增加策略/草稿/报告/消息与本人profile精确路径，单独开放一次性邮箱验证；增加认证相关路径限速。notification-contact与calendar无浏览器路由。Traefik已force-recreate。
- 服务涉及 account_center、iam、Python agent和ingest，以及web、pkg/mailer与deploy；未增加服务进程或中间件。
- 迁移：`account/00004_email.sql`、`agent/00002_strategies.sql`，已应用至本地业务库和测试库。

SMTP配置：在 `deploy/.env` 配置 `ST_SMTP_HOST`、`ST_SMTP_PORT`（587 STARTTLS或465 TLS）、`ST_SMTP_USERNAME`、`ST_SMTP_PASSWORD`、`ST_SMTP_FROM`、`ST_PUBLIC_URL`（用户可访问的前端地址），然后重启account_center和agent。凭据不要写入本文件或git。

验证记录：Python全量301 passed / 1 skipped，Ruff和mypy通过；Go build/vet/test通过，邮箱生命周期使用真实测试库验证；前端lint/build、26项单元测试、策略与原工作台浏览器回归通过。Postgres checkpoint密钥全库扫描用例通过，测试thread_id改为随机值以避免重复运行污染。未调用付费模型，未向真实邮箱投递。部署文件中独立新增的etcdkeeper配置属于并行用户工作，本功能未修改该配置。

## 1. 功能与现状

用户用自然语言描述分析策略，系统生成可检查的策略规则。用户核对标的、条件、执行时间、通知方式后启用；后台每天执行，保存结果并推送站内消息，可选邮件。策略输出条件是否满足、证据、原因及数据缺失情况。

当前代码已有：

- `agent/graph/nodes.py`：prepare → agent → tools → observe → agent，候选答案经 validate → finalize。
- `agent/graph/technical.py`：load → calculate → chart → receipt 技术研究子图。
- `agent/services/runner.py`：运行状态、结果持久化、SSE、模型配置读取与密钥脱敏。
- React 黑灰工作区、52px 左导航、自选列表与详情区、设置、用户名密码登录注册。

当前未实现策略编译、持久化调度、消息中心、邮件、邮箱账号与策略回测引擎。首版使用现有 A 股数据能力；未接入的数据范围和指标在生成阶段明确说明不支持，不能生成不可执行的规则。

## 2. Agent 图

### 2.1 策略生成图

```mermaid
flowchart TD
    S([自然语言输入]) --> P[prepare_strategy：读取本人上下文及支持能力]
    P --> A[parse_intent：提取标的、周期、条件与通知意图]
    A --> R[resolve_symbols：经 ingest 搜索并确认标的]
    R --> C{参数是否明确且受支持}
    C -->|有歧义或缺少关键条件| Q[clarify：返回待补充问题]
    Q --> W([等待用户补充后重新生成])
    C -->|不支持的能力| U([说明限制及可选修改])
    C -->|完整| B[compile_strategy：生成版本化规则 DSL]
    B --> V[validate_strategy：校验字段、指标、样本、成本与口径]
    V -->|可修正且次数未耗尽| B
    V -->|无法通过| U
    V -->|通过| D[preview_strategy：规则解释及执行计划]
    D --> E([保存草稿并展示给用户])
```

用户在预览中启用策略属于应用操作，放在图外；模型不能自行启用、修改调度或发送通知。含糊的“放量”“强势”等表述必须转成用户可见的具体条件供核对，缺少阈值时提出澄清，不能静默编造。

生成调用最多两次修正、最多四次模型调用、总时限90秒。复用 Responses API（store=false）、runtime context 与脱敏；只保存公开说明和规则，不保存模型私有 reasoning。生成也是异步长任务，支持 SSE 进度和本人历史查询。

### 2.2 每日执行图

```mermaid
flowchart TD
    T([到达执行时间或手动执行]) --> L[load_strategy：固定启用版本与标的快照]
    L --> C[check_calendar：确认执行日与数据截止时间]
    C -->|休市且仅交易日执行| SK([记录 skipped])
    C -->|交易日历未知| BL([记录 blocked 并说明原因])
    C -->|允许执行| F[fetch_required_data：按 DSL 获取必要数据]
    F --> E[evaluate_rules：确定性计算 true / false / unknown]
    E --> P[prepare：注入本次策略评估与证据]
    P --> A[agent：解释结果并选择补充研究工具]
    A -->|需要补充且预算允许| TO[tools：新闻、资金流、财务、技术研究]
    TO --> O[observe：登记证据、实际日期与缺失项]
    O --> A
    A -->|候选报告或预算收尾| V[validate：检查数字、来源及规则结论一致性]
    V -->|可修正且有预算| A
    V -->|通过或明确标注限制| FI[finalize：报告、逐条件结果与证据]
    FI --> END([交给运行器保存])
```

`prepare → agent → tools → observe → agent → validate → finalize` 复用现有研究图，策略执行作为新增编排图调用该子图。策略评估是只读事实输入，LLM 补充解释不能覆盖计算得到的条件结果。首版支持收盘日线规则，盘中及期货在数据契约完整后扩展。

继承现有预算：最多8次研究模型调用、12次工具调用、3个并发读工具、180秒总时限并预留30秒收尾。规则取数与计算也计入本次180秒预算，复用数据集缓存；超出成本预算的策略在启用前拒绝。单项取数最多60秒（含重试，受运行剩余预算限制）；无数据不补零，数据过旧不能当成本次满足条件。

技术研究子图新增明确的 `interactive` / `background` 执行模式。后台只生成计算结果与图表工件，不等待浏览器，不产生“已绘制”文案或回执失败。用户打开报告时才渲染工件；图形继续保存在运行事件中，不进入 checkpoint。

### 2.3 图外调度与通知

```mermaid
flowchart LR
    PG[(PostgreSQL 到期策略)] --> S[agent 内单实例调度器]
    S --> J[事务认领执行槽并创建运行]
    J --> G[每日执行图]
    G --> P[事务保存报告及通知 outbox]
    P --> N[站内消息及 SSE 通知]
    N --> UI[全局未读数与消息页面]
    P --> M[邮件投递器]
    M --> AC[account_center：读取本人已验证邮箱]
    AC --> SMTP[SMTP 邮件服务]
```

邮件投递器属于 agent，SMTP 是新增外部投递依赖，配置放部署环境。account_center 管理邮箱身份和验证流程，其验证邮件由该服务自身通过相同 SMTP 配置发送。agent 不直接读写 `account_*`；邮箱地址不进入图 state、checkpoint 或 SSE。

## 3. 规则 DSL 与执行语义

规则以有版本的 JSON DSL 保存，只允许白名单指标、比较和逻辑运算；不让模型生成并执行 Python、SQL 或任意代码。

示例输入：“每天收盘后检查贵州茅台，收盘价上穿20日均线且成交量超过前5日均量1.5倍时提醒，其他情况也保存报告。”

```json
{
  "schemaVersion": 1,
  "name": "茅台量价观察",
  "universe": { "type": "fixed", "symbols": ["600519.SH"] },
  "period": "day",
  "adjust": "qfq",
  "condition": {
    "op": "and",
    "args": [
      {
        "op": "cross_above",
        "left": { "field": "close" },
        "right": { "indicator": "SMA", "field": "close", "window": 20 }
      },
      {
        "op": "gt",
        "left": { "field": "volume" },
        "right": {
          "op": "mul",
          "args": [
            { "indicator": "SMA", "field": "volume", "window": 5, "lag": 1 },
            { "constant": "1.5" }
          ]
        }
      }
    ]
  }
}
```

- `cross_above` 同时检查前一根与当前根，前根左值≤右值且当前左值>右值；20日均线的穿越至少需要21根有效日线。
- `lag=1` 的5日均量不含当前日，至少需要6根有效样本；不得用当前日成交量参与基准造成口径漂移。
- 常数采用十进制字符串；价格与量值比较按确定的数值精度处理。记录请求与实际复权，不接受静默口径变化。
- 逐条件及整体状态均为 `true / false / unknown`。AND 有 false 则为 false，否则有 unknown 则为 unknown；OR 有 true 则为 true，否则有 unknown 则为 unknown。缺失不能当作未触发。
- 支持固定标的或本人自选股。自选股在每次运行开始时通过 account_center 获取并冻结，不在运行中漂移。首版每策略最多5个标的，与现有研究范围一致；超限提示缩小范围。
- 策略规则、调度、通知设置分别保存。规则更新生成新版本，运行保留旧版本引用；用户编辑原文后必须重新生成并校验。
- 有效执行结果区分 `triggered / not_triggered / insufficient_data`；报告另存研究状态 `complete / limited / failed`。模型故障时可保留已完成的规则评估，不能伪装成完整报告。
- 通知策略可选“每次完成”或“仅条件满足”；报告每次都保存。失败、阻塞和数据不足作为独立运行状态呈现，按设置发送异常通知。

## 4. 调度、运行和投递可靠性

首版沿用 agent 单执行进程，在 lifespan 中启动有界异步调度器，不引入 Redis、MQ、etcd 锁或新的服务进程。

- 用户看到 Asia/Shanghai，数据库保存 UTC 时间及显式 timezone；首版每日一个执行时间，可选“每天”或“仅交易日”。建议默认仅交易日16:00，启用前展示首次执行时间。
- 仅交易日依赖 ingest 新增的内部交易日历接口。按实际交易所查询；未知时记录阻塞，不能用周一至周五替代交易日。每天模式在休市日可分析最近一个交易日，但报告必须明示数据日期。
- 日线策略在收盘及数据就绪后运行；启用校验排除收盘前时间。若当日日线未就绪，有限延后检查，超过30分钟宽限后保存 `insufficient_data`，不拿上一日冒充当日。
- `strategy_id + revision + scheduled_for` 唯一约束作为执行槽；事务行锁认领并创建运行，同时推进 next_run_at。手动执行使用本人 `clientRequestId` 幂等，并记录固定版本；同一策略已有活跃运行返回409。
- 调度认领事务不包裹模型调用或 HTTP。后台最多两个策略运行并发，交互任务优先；超过容量的任务保留持久化待执行状态。
- 重启后只补执行30分钟宽限内的最近一个执行槽，较早执行槽记录 missed，避免批量过期分析。已开始但中断的运行标记 interrupted 并生成异常记录；未开始的持久化 queued 任务重新入队，checkpoint 不视为自动恢复。
- 暂停阻止后续执行，当前运行继续且绑定原版本；归档保留版本及报告。编辑启用策略时显示“保存并应用于后续执行”，不会修改当前运行。
- 报告、站内通知、邮件 outbox 在同一事务创建；消息按运行和类型唯一，投递按运行、渠道及收件身份版本唯一。调度及通知结果均不依赖浏览器在线。
- SSE 使用持久化通知 ID 续传，客户端按 ID 去重，断线降级刷新列表。现有 account_center 行情 WS 保持行情用途。
- 邮件使用有界超时与指数退避，最多5次、最长24小时；SMTP 未配置时不允许开启邮件渠道。单次邮件失败不回滚分析结果，站内显示投递失败。
- SMTP 无法保证恰好投递一次：发送成功后、写回状态前崩溃可能重复。固定 Message-ID 并记录尝试，采用至少一次投递语义，不宣称绝无重复。
- 邮件发送前复核收件邮箱仍属于本人且已验证；邮箱换绑、通知关闭或账号不可用时取消旧投递，不向旧地址补发。

## 5. 邮箱与登录注册

- 注册保留用户名与密码，新增可选邮箱。用户名新注册禁止包含 `@`；迁移前检查既有用户名，兼容处理后才能启用邮箱登录，避免名称和邮箱的登录歧义。
- 登录使用“用户名或邮箱”单输入框，加密码。邮箱统一约定去首尾空白、大小写不敏感匹配；用户名保留既有规则。邮箱长度校验独立于原用户名32字符上限。
- 邮箱经验证后才用于登录与报告投递。注册填邮箱仍可用用户名立即登录，页面提示验证状态；账号设置中可补填、修改、重发验证邮件。
- 邮箱归 account_center 所有，未验证邮箱作为限时 pending 绑定。验证成功时对已验证邮箱做唯一约束；未验证申请不能永久占用他人邮箱。
- 验证 token 使用高强度随机值，数据库只存摘要，30分钟过期、一次有效；重发使旧 token 失效。链接打开只展示验证页面，提交后才消费 token，避免邮件扫描器自动访问即完成验证。
- 验证页面不加载第三方资源，验证后从地址栏清除 token；日志不记录 token。对匿名验证、登录、注册及重发按来源与账号设置速率限制。
- 已验证邮箱修改前校验当前密码；新邮箱验证成功后原子替换，原邮箱在成功前仍有效。同一邮箱只能归属一个用户；对登录使用统一“账号或密码错误”，不暴露账号存在性。
- iam 继续只负责认证及 JWT；邮箱解析、唯一性、密码校验由 account_center 完成。内部凭证接口接受 identifier，保留 username 兼容期，不能两字段含糊冲突。

## 6. 页面设计

复用现有组件、黑灰配色、细边框与方角工作区；控件6px、浮层最多8px圆角。新增真实 React Router 路由，不用首页本地状态模拟页面导航。

| 页面 | 布局与主要操作 |
| --- | --- |
| `/strategies` | 左导航新增策略入口；顶部“策略 / 新建策略”；列表展示名称、标的、状态、执行时间、最近结果；支持启用、暂停、手动执行、归档 |
| `/strategies/new` | 双栏：左侧自然语言输入和补充问题；右侧依次展示可读条件、标的、数据周期、调度、通知、原文；底部“保存草稿 / 启用策略” |
| `/strategies/:id` | 左侧策略列表，右侧详情；“规则 / 运行记录”页签；编辑生成新版本，展示下次执行、最近状态与邮件状态 |
| `/strategies/:id/runs/:runId` | 报告标题、版本、计划时间、实际数据日期、结果；逐条件数值及证据；复用 AnalysisMessage、图表与可展开调用链 |
| `/notifications` | 全局导航消息入口及未读数；未读/全部切换；行内展示策略、摘要、时间；点击打开报告并标记已读，可全部已读 |
| `/settings` | 在模型配置外增加“账号与邮箱”；邮箱、验证状态、修改、重发验证。邮件渠道配置入口连接到邮箱状态 |
| `/login` | 登录框标签改为“用户名或邮箱”；注册增加选填邮箱，沿用 AuthField 错误提示与提交状态 |
| `/verify-email` | 简单验证结果页；未登录也可完成验证，不因此签发登录 token |

策略详情草图：

```text
┌────┬────────────────────┬──────────────────────────────────────────┐
│首页│ 策略        ＋新建 │ 茅台量价观察        [暂停] [立即执行]    │
│策略│                    │ 已启用 · 交易日 16:00 · 站内 / 邮件      │
│消息│ 茅台量价观察       ├──────────────────────────────────────────┤
│    │ 银行股趋势观察     │ 规则  运行记录                           │
│    │                    │ 标的：贵州茅台 600519.SH                 │
│    │                    │ 收盘价上穿 MA20                          │
│    │                    │ 成交量 > 前5日均量 × 1.5                 │
│    │                    ├──────────────────────────────────────────┤
│    │                    │ 执行时间       结果        报告          │
│    │                    │ 12-02 16:00    条件未满足  查看          │
│设置│                    │ 12-01 16:00    条件满足    查看          │
└────┴────────────────────┴──────────────────────────────────────────┘
```

上图仅说明布局，日期与结果是设计示例，不能作为实际数据接入页面。窄屏将列表和详情分路由展示；错误、加载、空列表、无邮箱、投递失败都有独立状态。

## 7. 拟新增或调整接口

以下是浏览器路径，Traefik 精确白名单匹配并改写 `/v1/` 为 `/internal/`，业务 API 默认 ForwardAuth；注册、登录及消费验证 token 的路径单独放行。接口仍使用统一响应包和 Unix 毫秒。

| 服务 | 方法与浏览器路径 | 用途 |
| --- | --- | --- |
| agent | POST `/v1/agent/strategy-drafts` | 自然语言及 clientRequestId，202返回 jobId；缺参数时在草稿结果返回 clarification |
| agent | GET `/v1/agent/strategy-drafts/:jobId` | 查询生成状态、问题或规则预览 |
| agent | GET `/v1/agent/strategy-drafts/:jobId/events` | 生成进度 SSE，支持 Last-Event-ID |
| agent | POST / GET `/v1/agent/strategies` | 从校验通过的本人草稿创建策略、分页查询 |
| agent | GET / PATCH `/v1/agent/strategies/:id` | 详情、保存新版本或启用/暂停/归档；携带 expectedVersion 防覆盖 |
| agent | POST `/v1/agent/strategies/:id/runs` | 手动执行，带 clientRequestId，202返回 jobId / runId |
| agent | GET `/v1/agent/strategies/:id/runs` | 分页运行历史，关联既有 run 查询及 events |
| agent | GET `/v1/agent/notifications` | 分页消息及未读数 |
| agent | GET `/v1/agent/notifications/events` | 全局消息 SSE，通知到达后刷新未读数 |
| agent | PATCH `/v1/agent/notifications/:id` | 标记本人单条已读 |
| agent | POST `/v1/agent/notifications/read-all` | 按传入最后可见ID标记已读，避免把并发新消息误标已读 |
| account_center | POST `/v1/account/auth/register` | 增加可选 email，响应邮箱验证状态 |
| iam | POST `/v1/iam/login` | 增加 identifier，兼容原 username，邮箱加密码登录 |
| account_center | GET `/v1/account/profile` | 本人邮箱、已验证和 pending 状态 |
| account_center | PUT `/v1/account/profile/email` | 申请绑定或换绑，验证当前密码，发送验证邮件 |
| account_center | POST `/v1/account/profile/email/resend` | 限速重发，返回通用结果 |
| account_center | POST `/v1/account/auth/email/verify` | 消费一次性验证 token；匿名可调用，依旧由网关注入内部密钥 |

新增内网接口：

- account_center `GET /internal/account/notification-contact`：通过内部密钥和 userId 查询本人已验证邮箱、身份版本及账号状态；不放行 Traefik。
- ingest `GET /internal/market/calendar?exchange=SSE&date=YYYY-MM-DD`：返回 open/closed/unknown、来源和日期；首版按支持交易所白名单处理，不放行 Traefik。
- account_center `/internal/account/auth/verify`：增加 identifier 解析，返回规范用户名；iam 的 token 与身份头仍使用规范用户名。

所有按ID读写都按当前 userId 查询，外部不能指定其他用户；生成草稿、策略、报告、通知及 SSE 同样检查所有权。分页统一 page / pageSize（20，上限200）。创建策略也带 clientRequestId；修改版本冲突返回409。

## 8. 数据与工程改动

agent 新增表均为 `trade_agent_*`：

- `trade_agent_strategy_draft`：生成原文、状态、澄清问题、DSL、归属、幂等ID；配套 draft_event 保存递增 SSE 事件。
- `trade_agent_strategy`：归属、当前生效版本、状态、调度、通知设置、next_run_at、乐观锁版本。
- `trade_agent_strategy_revision`：不可变原文、DSL、schemaVersion、解释及规则版本号。
- `trade_agent_strategy_execution`：计划执行槽、版本、标的快照、已有 run 关联、结果与异常；版本及时间唯一。执行时间不以 date 单独去重，避免手动/定时冲突。
- `trade_agent_notification`：归属、运行、标题、摘要、已读时间，ID用于 SSE 续传。
- `trade_agent_delivery`：outbox，运行、渠道、收件身份版本、状态、尝试次数、下次投递时间、脱敏错误；不持久化邮箱地址或邮件凭据。

account_center 增加 account_user 的邮箱及验证状态，配套 `account_email_verification` 保存 pending 邮箱、token 摘要、失效及消费时间。必要的限速状态保存在 account 前缀表，不引入缓存中间件。所有跨前缀关系只保存逻辑ID，不加外键。邮箱验证的可靠发送使用 account 前缀 outbox，不由 agent 写入。

工程落实顺序：

1. 审阅本图与默认行为；修改 AGENTS.md 中 agent 浏览器路径、调用用途、后台技术研究及邮箱通知契约。
2. account / agent migrations、策略 DSL、校验器和确定性执行器。
3. account 与 iam 的 `.api` 定义，经 goctl format / validate / api go 生成后补 logic；禁止手写骨架或修改生成 types/routes。
4. 策略生成图、每日编排图、调度器、报告及站内/邮件 outbox。
5. Traefik 精确路由及部署 SMTP 示例配置；新增 SMTP 密码只放 deploy/.env，示例文件仅占位。
6. React 策略页、报告、消息中心、账号邮箱设置与登录注册，复用现有样式和基础组件。
7. 单元及真实 PostgreSQL 集成验证、前端 lint/build、隔离浏览器验收和 design-qa.md 记录。

重点验证：规则穿越及样本边界、未知值、复权和日期；澄清与编译失败；调度幂等/暂停/重启/错过时间；报告和 outbox 原子性；通知断线续传；邮箱换绑及验证重放/限速；本人权限；后台不等图表回执；模型故障保留规则结果；全库扫描测试 Key 为零。测试邮件使用隔离 SMTP，不向真实收件人投递。

本文不涉及策略回测实现；后续回测复用同一 DSL 与确定性计算器，并另行定义历史数据、复权及无未来数据引用的约束。
