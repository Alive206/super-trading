# 实时行情

实时行情属于 `account_center`，不再单独启动 `realtime` 服务。

```text
浏览器 → Traefik → iam（申请连接凭证时校验登录）
               → account_center（一次性凭证、订阅、WebSocket）
ingest → account_center（查询活跃订阅、批量推送行情快照）
```

浏览器调用 `POST /v1/account/realtime/ticket`，Authorization 沿用现有 JWT。返回的 ticket 30 秒有效，只能使用一次；再连接同源 `/v1/account/realtime/ws?ticket=...`。WS 握手校验 Origin，Traefik 清除客户端身份与内部密钥头后注入内部密钥。长期 JWT 不放进 URL。

连接后发送 `{"type":"subscribe","symbols":["600519.SH"]}`，替换当前订阅，最多50个标的。服务返回 `subscribed`，随后发送 `snapshot`（symbol、quote、intraday、updatedAt）；quote 与 intraday 可部分缺失，不用零替代。每用户最多5条连接，连接最长1小时，20秒心跳，慢连接断开。断开后移除订阅；前端自动使用新 ticket 重连。

ingest 经 etcd 缓存发现 account_center，在有订阅时每轮合并标的、最多3个标的并行取数，并按所属实例推送。循环间隔15秒；单项来源等待最多6秒，实例请求最多5秒。仅当交易日历确认开市且处于交易窗口才连续取源；其他时段冷取一次，并继续转发缓存供重连客户端使用。新一天清空冷缓存，缺失来源允许重试。不开设公开快照发布接口。

前端首屏、历史分时、K线查询保留 HTTP。完整 WS 快照到达后停止定时行情轮询；连续45秒没有快照、连接失败或只收到部分数据时恢复 HTTP。ping/pong 正常不能掩盖行情发布停止。切换标的与卸载页面会清理连接。

内部接口：`GET /internal/account/realtime/subscriptions`、`POST /internal/account/realtime/snapshots`，必须带内部共享密钥；Traefik 不提供对应浏览器路由。浏览器链路经过 Traefik，ingest 服务间调用保持内网 HTTP 直连。

目前 Traefik 指向单个 account_center。ticket 和订阅保存在实例内存中，扩容前必须支持 ticket 与 WS 落到同一实例；不能直接轮询多个实例。无需数据库迁移，不读取其他服务归属表。

接口骨架由以下命令生成，再补 `logic/realtime`、连接升级 handler 和内存 Hub：

```powershell
goctl api format --dir api/account_center
goctl api validate --api api/account_center/account_center.api
goctl api go --api api/account_center/account_center.api --dir services/account_center --style gozero
```

浏览器回归：`node tests/realtime-fallback.e2e.mjs` 验证推送更新、暂停轮询、超时恢复 HTTP；`ST_TEST_BROWSER_TOKEN` 为有效测试会话时，`node tests/realtime.e2e.mjs` 验证实际 Vite → Traefik → account_center → ingest 链路。会话只通过环境变量传递，不存入测试文件。
