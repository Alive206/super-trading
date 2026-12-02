# 智能体技术研究工具

## 个股资金流超时修复（2026-12-02）

实际run25的get_fund_flow以TimeoutError结束；复现603099.SH发现接口已经取得个股数据，但等待行业查询后总耗时6.61秒，超过agent工具6秒预算。个股工具现传includeSector=false，不启动行业查询；浏览器默认综合接口给行业补充最多1秒，失败只记录缺口，不丢弃已取得的个股数据。个股源单次1.5秒、最多重试1次、总预算4.3秒，低于HTTP5秒及工具6秒。

AkShare明确报告东方财富Push2RateLimitError时不即时重试，进入跨标的300秒冷却，成功缓存仍可复用；接口返回503/50301及固定中文限流说明，agent不重试该状态且工具结果明确保留原因。空资金流不作为成功缓存，缺失历史窗口仍为null，零净流入保留为0。个股与行业数据不混用，部分成功的errors会进入模型观察。

已更新并重启ingest与agent，健康检查通过。真实调用603099.SH在2.687秒返回上游限流50301，后续600519.SH在冷却期立即返回同类状态；当前上游限流时无法声称获得最新资金流。回归覆盖行业挂起、只查个股、全失败、限流无重试与跨标的冷却、内部参数传递及ReAct模型观察。

流程（2026-12-02）：ReAct 主图 prepare → agent → tools → observe → agent，候选答案经 validate → finalize；模型通过 get_bars 获得 datasetId，再调用 analyze_technical 技术研究子图（load → calculate → chart → receipt），结果回到主模型继续决策。模型不支持函数工具调用时明确失败。运行依赖通过 runtime context 注入，不再通过 configurable 传递。

`AnalysisRequest` 使用 Pydantic 白名单参数：本人请求中的股票、情景、待检验论点、选择原因、最多五个指标、最多四类图形、20–240根日线窗口。工具通过 ingest HTTP 获取300根日线作为预热，使用实际 `adjusted` 标志；每次取数6秒超时，每次运行最多三次调用，每标的最多两张图。数据不足明确记录，不填零或猜测数值。

支持MA5/10/20/60、EMA5/10/20/60、BOLL20±2倍总体标准差、MACD12/26/9（双倍柱）、Wilder RSI6/12/14、KDJ9/3/3、WR9（负值口径）、CCI14、Wilder ATR14、OBV（股）、VOL（股）及MA5/10。分析图直接绘制工具返回的曲线，不使用主图其他公式重算。

图形支持斐波那契（0为终点，1为起点；区间绝对高低点按时间排序）、候选支撑阻力（区间极值）、趋势（收盘对交易柱序号OLS拟合）、范围（首尾收盘）。同根高低点不能构成斐波那契波段，记录不足。图形生成候选证据，不自动声称支撑有效、反转已确认或背离已成立。

`POST /v1/agent/conversations/{id}/messages` 增加可选 `chartClient`（默认false）。启用后研究节点等待每张图最多6秒；浏览器自动切当前同标的主图到日线及实际复权，加载缺失锚点并添加工具生成指标和绘图，通过 `POST /v1/agent/runs/{runId}/charts/{chartId}/result` 回传 `status=rendered|applied|failed`。用户切换到其他标的时不强行操控该图。接口鉴权和所有权与现有run一致，未知图返回404；重复回执幂等。回执与runner并发写事件以run行锁分配序号。

`chart` SSE事件包含曲线、K线、几何、情景和待检验论点，存入 `trade_agent_run_event`。`GET /v1/agent/runs/{id}` 返回 `charts` 供断线轮询及历史恢复。图形与完整曲线不进入checkpoint；技术观察、数值和状态以 `technical` 证据交给最终分析节点并参与数字校验。模型密钥只在模型对象内部，维持真实Postgres全表密钥搜索测试。

浏览器渲染失败不会声称完成；无回执仍可用计算结果。当前实现不将截图发送给模型，PNG用于用户导出。手工图形不覆盖，重复应用幂等，应用图形整体可撤销。手动“应用绘图”仍提供重放入口，需先加载对应历史K线。

## 事件与显示

2026-12-02展示调整：持久trace保留完整信息，前端通过 `process-presentation.ts` 按调用开始序号投影为公开进展文字与连续工具分组。工具摘要去重合并类别，默认折叠；展开后查看参数、结果及所属技术子步骤。内部prepare/tools/observe/validate等节点不在顶层逐项显示，模型候选答案不在过程区重复，最终答案保留原消息渲染。公开说明取自agent事件的 `result.summary`，不提取reasoning或编造进展文案。实时折叠状态由用户控制，后续SSE更新不强制打开，历史刷新同样恢复摘要结构。

参考本地 deepseek-harness 的 `packages/client/ui-chat/src/client/conversation-nodes/event-projection.ts`、`packages/api/session-controller/src/client/sessions/assistant-stream.ts` 与 `projection-store.ts`：持久事件和UI分层；seq去重；调用ID关联参数/结果；不同草稿轮次独立，最终保存替换草稿。实现位于本项目 `run-projection.ts`。`trace` 为开始/完成/失败的显示事件，含callId、parentId、time、arguments、result；历史run返回trace。`draft_reset` 清除旧轮次，SSE断线用Last-Event-ID恢复。文本最多约60ms或160字符合并后写数据库，SSE轮询100ms，Traefik立即flush。行情取数复用300根日线缓存，所有补充数据最多6秒。

查看 Astryx 0.7.17 的 ChatToolCalls 与 ChatMessageMetadata 类型及源码后，采用其分组折叠、状态、耗时、参数/结果展开和元信息行结构，基于现有React/Tailwind实现；未安装其依赖StyleX的新样式链路。工具步骤采用dsh投影思路，不输出模型私有推理。

模型统一通过 `ChatOpenAI(use_responses_api=True, output_version='responses/v1', store=False)` 调用 `/responses`，工具选择auto，预算收尾时关闭工具，SDK不做隐式重复重试，每次流式请求最多60秒，输出最多4096 token；Responses块只取可见text/output_text，支持function_call_output。测试通过真实SDK序列化与MockTransport验证路径、工具回传和流式增量，未调用付费模型。

本次不增加Go接口或迁移；新增业务逻辑位于 `services/trading_analytics/agent/{graph,tools,store,routers,services}`，前端位于 `web/src/components/chart` 与会话页面。Traefik逐路径放行run/chart回执；修改后需重建Traefik。
