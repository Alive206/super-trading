# Web 工程约定

继承根目录 AGENTS.md。本次保留 React 19 / Vite / TypeScript / pnpm，目录参考 initialize-web-project skill，路由按用户要求使用 react-router-dom。

- 页面在 `src/pages/<route>/index.tsx`，页面内部组件在该页 `components/`，类型在 `type.ts`，逻辑在 `hooks/`。
- 通用组件在 `src/components/common/`，shadcn CLI 生成的底层原语在 `src/components/ui/`。页面只通过 AppSelect、AppDialog、AppMenu 使用选择、弹窗、菜单。
- 页面导航用 React Router，不用本地 view 状态替代路由。真实接口继续通过 `src/api.ts`，SSE 复用现有认证与请求契约。
- `react-markdown` + `remark-gfm` 渲染模型输出，不渲染原始 HTML。
- 连续中性黑灰工作区、细线分隔，主工作区保持方角。参考 FastGPT 公共组件范式：浮层圆角 8px，控件圆角 6px，低对比边线、轻阴影和清晰的标题/内容/操作分区；禁止偏绿背景、渐变或交易操作。
- 仅保留真实登录、工作台与配置路由，不引入 demo 页面或模拟行情/消息请求。
- 单个源文件少于 1000 行。用 `cn()` 合并样式。
- 验证：`pnpm lint`、`pnpm build`；视觉和交互验证记录在根目录 design-qa.md。

- 股票图表领域组件在 `src/components/chart/`，内核使用 KLineChart；图形保存时间/价格锚点并按用户、股票、实际复权、周期隔离。切指标不能重建整个图表；不把画线存到 agent checkpoint。
- 指标保留 `pages/home/lib/indicators.ts` 的公式，图表适配在 chart/lib；绘图计算/存储/撤销修改需运行 `pnpm test`。
