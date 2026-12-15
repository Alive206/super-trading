# AGENTS.md

本文件是 **super-trading** 交易分析平台的工程公约，供 AI 编码代理与人类开发者共同遵守。

**核心原则：Go 侧 go-zero 代码一律先由 goctl 生成，再在生成文件中补业务逻辑。禁止手写 go-zero 骨架代码。**

---

## 1. 项目定位与架构

面向 **A 股 + 期货** 的分析平台：行情拉取、实时行情推送、LangGraph 智能分析、策略回测。**本项目不做交易下单**，代码与文档中不引入下单、持仓变更、资金划转相关接口。

| 维度 | 选型 |
| --- | --- |
| Go 业务 | go-zero（rest）：iam、账号中心（含实时行情订阅与推送） |
| Python 计算 | FastAPI + uvicorn：数据拉取服务、智能体服务（含回测） |
| 智能体 | LangGraph |
| 数据库 | PostgreSQL，全项目唯一数据库。单实例，每个服务独占一个库 |
| 服务发现 | etcd，**仅**用于服务注册与发现 |
| 服务间通信 | HTTP/JSON（行情 WebSocket 经 traefik 反代） |
| 数据源 | Tushare / AkShare；分时、报价与指数支持腾讯财经 / 新浪财经降级 |
| 前端 | React 19、Vite 8、Tailwind CSS、shadcn/ui |

```
浏览器（HTTPS / WSS）
   │
   ▼
traefik :8880（宿主机）  统一入口：路由 + ForwardAuth 鉴权
   ├──► iam      :8883  (go-zero)   登录、签发 JWT、校验 token（ForwardAuth）──► super_trading（iam_*）
   ├──► account_center :8881  (go-zero)   注册、账号密码校验、自选股、模型配置、行情 WS ──► super_trading（account_*）
   ├──► ingest   :8101  (FastAPI)   ──► super_trading（trade_market_*）
   └──► agent    :8102  (FastAPI)   ──► super_trading（trade_agent_*）

iam ──► account_center（校验账号密码）
agent ──► ingest、account_center（取数）
ingest ──► account_center（推送行情，拉取活跃订阅标的）
```

### 进程与职责

| 进程 | 语言 | 目录 | 端口 | 职责 | 数据库表前缀 |
| --- | --- | --- | --- | --- | --- |
| traefik | 镜像 | `deploy/traefik/` | 8880（宿主机） | 统一入口，路由，ForwardAuth，注入与剥离身份头 | 无 |
| iam | Go | `services/iam/` | 8883 | 登录、签发 JWT、校验 token（ForwardAuth 端点）、角色 | `iam_` |
| account_center | Go | `services/account_center/` | 8881 | 注册、账号密码校验（内部接口）、用户查询、自选股、模型配置、行情订阅与 WS 扇出（内存） | `account_` |
| ingest | Python | `services/trading_analytics/ingest/` | 8101 | 行情拉取与增量同步、K 线查询、新闻与板块取数、快照推送 | `trade_market_` |
| agent | Python | `services/trading_analytics/agent/` | 8102 | LangGraph 分析、回测引擎、会话与运行事件流 | `trade_agent_` |

所有业务表位于同一个库 `super_trading`，按前缀隔离归属。LangGraph checkpoint 表（`checkpoints`、`checkpoint_blobs`、`checkpoint_writes`、`checkpoint_migrations`）由库本身决定表名，不带前缀，属于唯一例外。

### 调用白名单

只允许下表中的调用。调用关系是无环的有向图。

服务间调用不设白名单，内网服务之间可以自由调用，但每一次调用都必须带内部共享密钥（见下方硬边界）。下表记录当前已有的调用关系，新增调用时补一行。

| 调用方 | 被调方 | 用途 |
| --- | --- | --- |
| traefik | iam（ForwardAuth）、account_center、ingest、agent | 入口路由与鉴权 |
| iam | account_center | 校验账号密码（`POST /internal/account/auth/verify`） |
| agent | ingest | 智能分析、策略与回测取数；读取日线、报价、分时、资金流、财务披露、交易日历与全市场批量策略筛选 |
| agent | account_center | 读取生效的模型配置、自选股与本人已验证通知邮箱（只读） |
| ingest | account_center | 推送行情快照；读取各实例活跃订阅标的 |

### 硬边界

- 浏览器只访问 traefik（宿主机 8880）。iam、account_center、ingest、agent 都在内网，不映射到宿主机。例外：traefik 控制台（Dashboard）映射到宿主机 `127.0.0.1:8080`，etcd 管理控制台（Etcd Keeper）映射到 `127.0.0.1:8081`；两者只供本机运维使用，不承载业务流量，不对外网开放。Etcd Keeper 通过 Docker 内网连接现有 `etcd:2379`，仅用于服务发现数据的运维管理。
- 认证由 iam 负责。浏览器请求先经 traefik 的 ForwardAuth 调 iam 校验 JWT。通过后，traefik 把 iam 返回的 `X-User-Id`、`X-Username`、`X-Roles` 写入请求头转发给下游。下游只信任这三个头，且它们只来自 traefik。
- 防伪造：traefik 在转发前删除客户端传入的 `X-User-Id`、`X-Username`、`X-Roles`，并注入共享密钥头 `X-Internal-Secret`（取值来自环境变量 `ST_INTERNAL_SECRET`）。下游服务校验该密钥，不匹配返回 401。密钥只放在 `deploy/.env`，不进入代码和 git。
- 表前缀即归属：`account_*` 只由 account_center 读写，`iam_*` 只由 iam 读写，`trade_market_*` 只由 ingest 读写，`trade_agent_*` 只由 agent 读写。跨前缀的读写禁止，数据通过 HTTP 获取。
- 同一前缀内允许外键。跨前缀外键禁止。
- `/internal/*` 路径只供内网服务间调用。traefik 采用白名单：只有 `routes.yml` 里列出的浏览器路径才有路由，其余路径（包括 `/internal/*` 与运维接口）返回 404。新增浏览器接口必须显式加路由，不用 `PathPrefix` 整段放行服务前缀。
- etcd 只做服务发现，不做配置中心、分布式锁、消息队列。
- Go 与 Python 之间只用 HTTP/JSON。不引入 gRPC、MQ、Redis。WS 只用于 account_center 对浏览器的行情推送。
- 本项目不做交易下单。遇到下单、委托、持仓变更、资金划转相关的接口或代码时，停止并与用户确认。
- 任一条边界变更（如引入配置中心或 MQ），先改本文件，再改代码。

### 关键链路

- **通用链路**：浏览器 → traefik（路由规则匹配路径前缀）→ 需要鉴权的路由先经 ForwardAuth 调 iam 的 `/internal/iam/verify` → 通过后注入身份头并剥离客户端同名头 → 直连下游服务。
- **登录**：浏览器 → traefik `/v1/iam/login` → iam 调 account_center `/internal/account/auth/verify` 校验密码 → iam 签发 JWT。注册仍走 account_center（`/v1/account/auth/register`，不鉴权），邮箱必填，新账号验证邮箱前不得登录；相同用户名、密码与邮箱可在60秒后重发验证邮件。既有账号保留登录能力。
- **智能分析与策略**：浏览器经鉴权访问 conversations、runs、strategy-drafts、strategies、notifications 的明确白名单路径；长任务返回202与jobId，SSE持久化续传。策略生成经用户启用，每日调度复用研究图；确定性规则计算不由模型覆盖。agent单执行进程通过PostgreSQL事务认领任务、保存报告与通知outbox，不使用etcd锁。后台技术研究不等待浏览器回执。
- **自然语言策略**：常见模糊描述采用可见默认参数并由用户预览启用（近一个月=20交易日，上涨趋势=收盘价高于MA20且MA5高于MA20，最强=窗口涨幅降序，默认前5只）。全市场条件筛选由ingest通过内部HTTP批量计算，只读trade_market_*；agent不逐股请求全市场。报告保留实际数据日期、价格口径、覆盖数与剔除数，未覆盖标的不得冒充已分析。筛选首版默认不复权并在预览说明，要求前复权时只纳入具备完整因子的标的。最多5只指研究结果数量，不限制筛选范围。 生成必须经过模型和本轮市场调查，不以模板绕过；模型自主设计有依据的多因子条件与正权重，确定性引擎计算归一化评分及排名。历史检查按时间切片，明确区分描述性样本检查与样本外验证，不声称发现有效规律。当前自动执行因子仅使用日线OHLCV，财务与资金流只作研究依据；明确要求不支持的硬条件须澄清，禁止静默替换。
- **邮箱与邮件**：account_center管理邮箱绑定与一次性验证，iam支持已验证邮箱加密码登录。agent通过内部只读notification-contact接口取已验证邮箱，SMTP在图外投递；站内消息由agent持久化并经SSE推送。SMTP密钥只放deploy/.env，邮箱不进入checkpoint。验证邮件由account_center持久化outbox投递。
- **自选股与模型配置**：agent 调用 account_center 的内部只读接口获取。明文 Key 只在内网传输，不经过 traefik，不写入任何持久化存储、事件或 checkpoint。
- **实时行情**：浏览器经 traefik ForwardAuth 调 `POST /v1/account/realtime/ticket` 获取30秒一次性凭证，再经 traefik `GET /v1/account/realtime/ws?ticket=...` 建立 WS；WS 路由剥离身份头并注入内部密钥，account_center 校验一次性凭证及 Origin（握手无需长期 JWT URL）。连接最长1小时，ping/pong、慢连接断开与订阅上限由 account_center 管理。ingest 经 etcd 缓存发现 account_center 所有实例，HTTP/JSON查询各实例活跃订阅并按实例批量推送报价/分时快照；仅内网共享密钥可调用，traefik不开放这些路径。已知休市日和非交易时段只对新订阅取一次快照；交易日历未知时仅冷启动取一次，不用星期几冒充开市。前端首屏/历史分时仍走HTTP，WS健康后停止定时轮询，断线降级轮询并自动重连。

---

## 2. 目录结构

顶层分为 `deploy/`（部署与入口）、`api/`（接口定义）、`services/`（业务子系统）、`pkg/`（公共库）、`web/`（前端）。每个业务子系统只占一个目录，互不嵌套。新增 Go 服务时，在 `services/<name>/` 建目录，并在 `api/<name>/` 下建同名的接口目录。

```
super-trading/
├── AGENTS.md
├── go.mod                              # module super-trading，Go 单模块
│
├── deploy/                             # ★ 部署与入口
│   ├── docker-compose.yaml             # etcd、postgres、traefik
│   ├── .env                            # 密钥（不入库）
│   ├── .env.example                    # 变量清单（占位值，入库）
│   ├── traefik/
│   │   └── dynamic/
│   │       └── routes.yml              # ★ 入口路由、ForwardAuth、身份头与密钥注入
│   ├── postgres/init/                  # 初始化建库
│   └── migrations/                     # goose SQL，按表前缀分目录，各自版本表
│       ├── account/                    # → super_trading，表前缀 account_
│       ├── iam/                        # → super_trading，表前缀 iam_
│       ├── market/                     # → super_trading，表前缀 trade_market_
│       └── agent/                      # → super_trading，表前缀 trade_agent_
│
├── api/                                # ★ 接口定义（.api），每个 Go 服务一个目录
│   ├── iam/
│   │   ├── iam.api                     # 主文件：info + import 各组文件，不写接口
│   │   └── auth.api                    # 组 auth：登录、ForwardAuth 校验
│   └── account_center/
│       ├── account_center.api          # 主文件：info + import 各组文件，不写接口
│       ├── account.api                 # 组 account：注册、账号密码校验、用户查询
│       ├── watchlist.api               # 组 watchlist：自选股
│       ├── llmconfig.api               # 组 llmconfig：模型配置
│       └── realtime.api                # 组 realtime：行情凭证、WS 与内部快照
│
├── services/                           # ★ 业务子系统，一个子系统一个目录
│   ├── iam/                            # Go：登录、签发 JWT、ForwardAuth 校验、角色
│   │   ├── iam.go                      # 入口：内部密钥中间件、etcd 注册
│   │   ├── etc/iam-api.yaml
│   │   └── internal/{config,handler/auth,logic/auth,svc,types}
│   ├── account_center/                 # Go：账号、自选股、模型配置、实时行情订阅与 WS
│   │   ├── accountcenter.go            # 入口（goctl 按 service 名生成，下划线被去掉）
│   │   ├── etc/accountcenter-api.yaml
│   │   └── internal/{config,handler/{account,watchlist,llmconfig,realtime},logic/...,svc,types,domain}
│   └── trading_analytics/              # Python：统一一个 uv 项目，内含 ingest、agent
│       ├── pyproject.toml
│       ├── uv.lock
│       ├── shared/                     # 跨服务复用
│       │   ├── settings.py             # 环境变量（pydantic-settings），读取 deploy/.env
│       │   ├── registry.py             # etcd 注册
│       │   ├── discovery.py            # etcd 发现
│       │   ├── internal_auth.py        # /internal/* 共享密钥校验
│       │   ├── db.py                   # psycopg 连接池（库 super_trading）
│       │   └── http.py                 # 统一响应 / 错误
│       ├── ingest/                     # 行情拉取、K 线、新闻与板块取数
│       ├── agent/                      # LangGraph 分析、回测、会话与运行事件流
│       └── tests/
│
├── pkg/                                # Go 公共库（手写），跨服务共用，不按服务拆分
│   ├── discovery/                      # etcd 注册 / 发现
│   ├── internalauth/                   # X-Internal-Secret 中间件
│   └── response/                       # 统一响应包装
│
└── web/                                # React
```
---

## 3. 环境

| 工具 | 版本 | 说明 |
| --- | --- | --- |
| Go | 1.24.3 | |
| goctl | 1.8.4 | |
| go-zero | v1.9.4 | 已验证在 Go 1.24.3 下编译通过 |
| Python | 3.11 | |
| uv | 与 `uv.lock` 一致 | Python 依赖管理 |
| PostgreSQL | 16（待确认） | 本地由 `deploy/docker-compose.yaml` 启动 |
| etcd | 3.5 系列（待确认） | 需开启 gRPC gateway |
| Node / pnpm | 24 / 10 | |

> go-zero v1.11.0 要求 Go ≥ 1.25，当前工具链不满足，**勿升级到 v1.11+**，除非先升 Go。

安装 goctl：

```bash
go install github.com/zeromicro/go-zero/tools/goctl@v1.8.4
```

---

## 4. goctl 生成工作流（核心）

### 4.1 标准流程

```bash
# 1. 定义 / 修改接口：接口写在组文件里，主文件只 import 组文件
vim api/account_center/account.api

# 2. 格式化 + 校验（改完 .api 必做，校验主文件）
goctl api format --dir api/account_center
goctl api validate --api api/account_center/account_center.api

# 3. 生成骨架：每个服务的主 .api 对应一个独立目录
goctl api go --api api/account_center/account_center.api --dir services/account_center --style gozero
goctl api go --api api/iam/iam.api                       --dir services/iam            --style gozero

# 4. 在生成的文件里补逻辑
#    internal/logic/<group>/<name>logic.go
#    需要新依赖时改 internal/svc/servicecontext.go 与 internal/config/config.go

# 5. 入口路由：只改 deploy/traefik/dynamic/routes.yml，不生成代码（改后重建 traefik 容器）

# 6. 编译验证（单模块，一次构建全部 Go 服务）
go build ./... && go vet ./...
```

生成的入口文件与 yaml 名字以 goctl 输出为准。`service` 名不允许连字符，所以服务名写成 `account_center-api`，生成的是 `accountcenter.go` 与 `etc/accountcenter-api.yaml`（下划线被去掉），**不要**假设是 `account_center.go`。

### 4.2 多服务的生成规则（重要）

每个 Go 可部署服务 = 一个主 `.api` = 一个目录，**不可合并**。traefik 不生成代码，不设 `.api`。

| 主 `.api` | 生成目录 | 启动命令 | 端口 |
| --- | --- | --- | --- |
| `api/account_center/account_center.api` | `services/account_center/` | `go run ./services/account_center -f services/account_center/etc/accountcenter-api.yaml` | 8881 |
| `api/iam/iam.api` | `services/iam/` | `go run ./services/iam -f services/iam/etc/iam-api.yaml` | 8883 |

**为什么不能合并**：`goctl api go` 每次都会**重写**目标目录的 `internal/handler/routes.go` 与 `internal/types/*.go`。两个主 `.api` 指向同一目录时，后跑的会覆盖先跑的路由与类型。

**api 目录与 group**：每个服务的 `api/<服务>/` 下，主文件通过 `import` 引入若干组文件。每个组文件是一组功能相近的接口，在 `@server` 里声明 `group`，生成物为 `internal/handler/<group>/`、`internal/logic/<group>/`。新增组文件后必须在主文件里 `import`，否则 goctl 不会生成它。

### 4.3 重跑生成的正确姿势

已实测：goctl **保留**已存在的 `handler/<group>/*handler.go` 与 `logic/<group>/*logic.go`（只重建 `types/` 与 `routes.go`）。

| 文件 | 重跑后 | 说明 |
| --- | --- | --- |
| `internal/types/*.go` | 覆盖 | 从 `.api` 全量重建 |
| `internal/handler/routes.go` | 覆盖 | 路由注册，勿手改 |
| `internal/handler/<group>/*handler.go` | **保留** | 已存在则不覆盖 |
| `internal/logic/<group>/*logic.go` | **保留** | 业务逻辑安全 |
| `internal/svc/`, `internal/config/` | 保留 | 新服务首次生成 |
| `etc/*.yaml` | 保留 | |
| `deploy/traefik/dynamic/routes.yml` | 手工维护 | 不由 goctl 生成 |


**注意**

- 重跑后 `types/` 会丢手写内容，公共类型一律写进 `api/*.api`。
- 改了 `.api` 里的字段，旧的 handler/logic **不会自动同步**，需人工核对。
- 新增 logic 依赖前，先想清楚是放在 `svc.ServiceContext` 还是 logic 内部构造。

### 4.4 常用生成命令

```bash
# 类型分组（每个 .api 一个类型文件，避免 types 文件膨胀）
goctl api go --api api/account_center/account_center.api --dir services/account_center --type-group

# 模型层（PostgreSQL）：只为 account_ 前缀的表生成，且须先执行 account 迁移
goctl model pg datasource \
  --url "$ST_DSN" \
  --table "account_*" --dir services/account_center/internal/model --style gozero
```

> 不加 `--cache`（`-c`）：go-zero 的模型缓存依赖 Redis，本项目不引入 Redis。
> `goctl model pg` 只支持读取在线数据库，没有 DDL 离线模式。

---

## 5. etcd 服务发现契约

### 5.1 key 格式（**必须严格一致**）

go-zero 的 `discov.Publisher` 写入的 key 是 `{key}/{leaseID}`，消费方以 `{key}/` 为前缀 watch。Python 侧必须对齐：

```
/super-trading/{service}/{leaseID}  →  "10.0.0.5:8101"
```

- `service` 取值：`iam`、`account_center`、`ingest`、`agent`
- value 为**可直接连接的 `ip:port`**（不带 scheme）
- etcd 必须开启 gRPC gateway（Python 走 `/v3/*` HTTP 接口）：

```bash
etcd --enable-grpc-gateway --listen-client-urls http://0.0.0.0:2379 --advertise-client-urls http://127.0.0.1:2379
```

### 5.2 注册与发现的归属

| 进程 | 注册 | 发现 |
| --- | --- | --- |
| traefik | 否 | 文件 provider 静态配置，地址写在 `deploy/traefik/dynamic/routes.yml` |
| iam | 是 | account_center（校验密码、查用户名） |
| account_center | 是 | 无 |
| ingest | 是（单实例部署） | account_center（推送快照与活跃订阅） |
| agent | 是 | ingest（取数与交易日历）、account_center（自选股、模型配置与通知邮箱，只读） |

与调用白名单保持一致。新增发现关系时，先改第 1 节的白名单。

### 5.3 Go 侧

`pkg/discovery/registry.go`（已编译验证）：

```go
package discovery

import (
	"context"
	"fmt"
	"time"

	"github.com/zeromicro/go-zero/core/discov"
)

type Registrar struct{ pub *discov.Publisher }

func NewRegistrar(endpoints []string, key, addr string) *Registrar {
	return &Registrar{pub: discov.NewPublisher(endpoints, key, addr)}
}

func (r *Registrar) Start() error { return r.pub.KeepAlive() }
func (r *Registrar) Stop()        { r.pub.Stop() }

// Watch 监听 key 下所有健康实例，回调返回最新地址列表。
func Watch(endpoints []string, key string, onChange func([]string)) error {
	sub, err := discov.NewSubscriber(endpoints, key)
	if err != nil {
		return err
	}
	sub.AddListener(func() { onChange(sub.Values()) })
	onChange(sub.Values())
	return nil
}

// Pick 拉取一次地址，供 HTTP 客户端做轮询。
func Pick(ctx context.Context, endpoints []string, key string) (string, error) {
	sub, err := discov.NewSubscriber(endpoints, key)
	if err != nil {
		return "", err
	}
	defer sub.Close()
	vals := sub.Values()
	if len(vals) == 0 {
		return "", fmt.Errorf("no healthy instance for %s", key)
	}
	return vals[int(time.Now().UnixNano())%len(vals)], nil
}
```

### 5.4 Python 侧

`services/trading_analytics/shared/registry.py`（已自检通过，纯标准库）：

```python
import base64, json, threading, urllib.request


def _b64(v: str) -> str:
    return base64.b64encode(v.encode()).decode()


class EtcdRegistrar:
    """etcd v3 HTTP gateway 注册器，key 格式与 go-zero discov 对齐。"""

    def __init__(self, endpoints, service, value, ttl=10, prefix="/super-trading"):
        self.base = endpoints[0].rstrip("/")
        if not self.base.startswith("http"):
            self.base = "http://" + self.base
        self.key_prefix = f"{prefix.rstrip('/')}/{service.strip('/')}"
        self.value, self.ttl = value, ttl
        self.lease_id = self.reg_key = None
        self._stop = threading.Event()
        self._thread = None

    def _post(self, path, payload):
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read() or b"{}")

    def register(self):
        self.lease_id = self._post("/v3/lease/grant", {"TTL": str(self.ttl)})["ID"]
        self.reg_key = f"{self.key_prefix}/{self.lease_id}"
        self._post("/v3/kv/put", {
            "key": _b64(self.reg_key),
            "value": _b64(self.value),
            "lease": self.lease_id,
        })

    def _keepalive_loop(self):
        while not self._stop.wait(max(1, self.ttl // 3)):
            try:
                if self.lease_id is None:
                    self.register()
                    continue
                self._post("/v3/lease/keepalive", {"ID": self.lease_id})
            except (urllib.error.URLError, OSError, KeyError):
                self.lease_id = None

    def start(self):
        self.register()
        self._thread = threading.Thread(target=self._keepalive_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
```

FastAPI 生命周期挂载：

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from shared.registry import EtcdRegistrar
from shared.settings import settings

@asynccontextmanager
async def lifespan(app: FastAPI):
    reg = EtcdRegistrar(
        endpoints=settings.etcd_endpoints,
        service="ingest",
        value=f"{settings.advertise_host}:{settings.port}",
        ttl=10,
    ).start()
    try:
        yield
    finally:
        reg.stop()

app = FastAPI(lifespan=lifespan)
```

### 5.5 Go 调用 Python 的约定

Agent 分析采用一个 ReAct 主图：prepare → agent → tools → observe → agent，候选答案经 validate 后 finalize；技术研究封装为 analyze_technical 工具，内部使用取数、计算、绘图与回执子图。报价、新闻、资金流等按模型选择调用，不再固定全量预取。新增能力优先注册工具，复杂执行过程可封装子图。节点与工具的开始、增量结果、完成、失败都经持久化 SSE 展示，保留 callId、parentId、node、tool 与 seq，不输出模型私有 reasoning。

涉及明确标的的分析必须以“未来1—5个交易日趋势预测总结”作为正文最后一节，分别给出1—2和3—5个交易日方向、成立条件、失效条件及本轮同标的证据引用；多个标的分别判断。方向必须由日期有效的行情或技术证据支持，交易日不能用自然日或普通工作日代替。缺少总结或引用时在既有预算内修正；仍不合格则追加“无法判断”及已有证据或缺口，不编造方向、目标价或概率。数据缺口在正文前折叠展示，证据覆盖与预测确定性分开。

运行依赖通过 LangGraph runtime context 注入，configurable 只放 thread_id 等非敏感标识；会话历史按本人权限有界加载，旧证据不能冒充本轮证据。默认每次最多8次模型调用、12次工具调用、3个并发读工具、180秒总时限并预留30秒收尾，技术工具仍最多3次、每标的2张图。单项市场数据含重试最多60秒，图表回执最多6秒。预算耗尽关闭工具，输出已有证据或明确缺失；不支持function calling时明确失败。首版运行器仍为单执行进程，checkpoint不代表自动恢复。

- 用 `pkg/xhttp` 统一构造客户端，**必须设超时**：账号类查询默认5s；市场数据查询与工具含重试共用60秒总预算，数据源留出2秒响应余量；智能分析与回测异步返回。
- 地址通过 `discovery.Watch` 缓存到本地原子值，请求时轮询，**不要每次请求都连 etcd**。
- 失败重试 ≤ 2 次，仅对幂等 GET 重试。
- 透传 `X-Request-Id`，便于跨语言串联日志。
- 实时行情推送契约：浏览器 WS 消息 `subscribe` 携带股票 symbols（最多50个，替换当前订阅）；服务回 `subscribed` 后按 `snapshot` 推送 symbol/quote/intraday/updatedAt，价格与成交量单位保持既有HTTP口径。连接断开立即移除订阅；每标的保留最后快照供新订阅回放。ingest 每15秒按活跃集合合并取源，所有快照按实例拥有的订阅发送，不广播API Key或请求头。
- Agent 分析继续通过 ingest 的既有 HTTP 接口取数；每项补充数据最多等待60秒（含重试，仍受运行剩余预算及30秒收尾预留限制），失败只记录缺失，不生成替代事实。消息来源按本人运行的 `result.evidence` 查看，保留证据编号用于校验，界面展示中文方向与来源角标。
- 个股资金流工具使用 `/internal/market/stocks/{symbol}/fund-flow?includeSector=false`，只读取个股主力资金流及实际日期。浏览器默认仍可带行业补充，个股与行业分别最多等待58秒并保留成功项；个股单次取源最多58秒、最多重试1次，取源重试共用58秒预算，服务HTTP与工具含重试最多60秒。东方财富明确限流不即时重试，冷却300秒；限流返回503/50301，agent保留中文限流原因且不做HTTP重试。缺数据不填零，不将行业资金流替代个股资金流。
- 技术研究节点按情景选择 MA/EMA/BOLL/MACD/RSI/KDJ/WR/CCI/ATR/OBV/VOL 与斐波那契、候选支撑阻力、趋势拟合、区间测量。用户模型配置支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 与 Gemini API，agent 按配置协议构建支持工具调用的模型；Responses 请求设置 `store=false`。所有协议只解析可见文本和工具调用，不输出模型私有 reasoning。分析图采用独立日线及实际复权口径，通过 run 的 `chart` SSE 事件下发，浏览器自动在当前同标的主图切日线、对齐实际复权并应用指标和绘图，经 `POST /v1/agent/runs/{runId}/charts/{chartId}/result` 回传 rendered/applied/failed 状态。计算结果和论点进入证据，图形锚点及曲线只存 `trade_agent_run_event`，不进 checkpoint；用户工作区绘图仍由前端本地保存。每次运行最多三次技术工具调用，每标的最多两张图，回执最多等待6秒，失败不冒充已绘制。不支持工具调用的模型使用显式标注的情景规则。trace事件包含稳定调用ID、时间、状态、参数/结果；SSE按seq回放去重，draft_reset替换上一轮草稿，文本增量批量写事件，浏览器呈现可展开调用链。
- K 线 `/internal/market/stocks/{symbol}/bars` 支持排他的 `before=YYYY-MM-DD` 游标，返回 `hasMore`。历史缓存保存在 `trade_market_kline_bar`，不设过期或固定最早年份；缺页由 ingest 分段取源、落库后返回，图表向左滚动按需续载。上游实际历史起点与查询覆盖范围保存在 `trade_market_bar_cache`，失败不得标记覆盖。实时报价与历史复权价分开显示。

## 6. 编码约定

### Go（services 通用）

- 业务逻辑只写在 `internal/logic/`，handler 保持薄。
- 错误返回 `errorx.NewCodeError`，不裸 `errors.New` 直接出网关。
- 外部依赖（etcd 客户端、下游服务客户端、数据库连接池）注入各自的 `internal/svc/servicecontext.go`。
- 时间统一 UTC 存储、按 `Asia/Shanghai` 展示；交易时段判断显式处理节假日。
- 金额与价格用 `decimal`，不用 float64 做累加。
- 禁止在 `internal/types/`、`routes.go` 里手写代码。

### services/*（Go 业务服务）专属

- 每个服务独立端口、独立 yaml、独立二进制，可单独扩缩容。
- 业务服务不做 JWT 校验。身份由 traefik 经 ForwardAuth 调 iam 得到，写入 `X-User-Id`、`X-Username`、`X-Roles` 后转发。
- 所有 `/internal/*` 接口必须校验 `X-Internal-Secret`（`pkg/internalauth` 与 `services/trading_analytics/shared/internal_auth.py`），不匹配返回 401。
- iam 持有 `AccessSecret` 用于签发与校验 JWT，并调 account_center 的 `/internal/account/auth/verify` 校验密码。
- account_center 内置行情 Hub，接受 traefik（`/internal/account/realtime/ticket`、`/internal/account/realtime/ws`）及 ingest（仅内网 `/internal/account/realtime/subscriptions`、`/internal/account/realtime/snapshots`）调用。ticket 与 WS 首版共用单 account_center 实例的内存状态；多实例必须先补跨请求粘性/凭证路由，不能假设多个内存Hub共享订阅。行情数据仍归 ingest；Hub 不访问 trade_market_*，不存数据库。
- 业务服务不得回显请求头。`X-Internal-Secret` 会出现在下游请求中，回显会泄露密钥。
- 领域模型放 `internal/model/`（goctl 生成）与 `internal/domain/`（手写）。
- 服务间的直连只能走第 1 节的调用白名单。白名单之外的数据获取需要先修改白名单，不得绕过。

### Python

- 依赖用 `pyproject.toml` + `uv` 管理，禁止裸 `pip install` 进全局环境。
- 路由层只做校验与转换。计算放包内的 `services/`，外部数据访问放 `datasource/`，数据库读写放 `store/`。
- 对内接口（`/internal/*`）用 Pydantic 模型声明请求与响应。
- 数据源调用必须有超时、重试与本地缓存（Tushare 有频次限制）。
- 禁止在事件循环里跑阻塞 IO。数据抓取用 `run_in_executor` 或异步客户端；数据库用 psycopg 异步连接池（`shared/db.py`）。
- SQL 全部参数化，不拼接字符串。
- 每个 `services/trading_analytics/<svc>/main.py` 启动时注册 etcd，退出时注销（见第 5 节）。
- LangGraph 的 state 必须可序列化。节点只通过 state 通信，不共享可变全局对象。
- **明文 API Key 不进入 state、不进入 `configurable`**。已用真实 Postgres checkpointer 验证：`configurable` 的值会被复制进 checkpoint 的 `metadata` 列并落库（曾因此泄露测试 Key）。state 写入 `checkpoints` 与 `checkpoint_blobs`。因此 Key 只能封装在模型对象内部（如 `ChatOpenAI` 的 `api_key`），由节点通过模型对象调用，不以字符串形式出现在任何可持久化的位置。
- 有一条测试必须存在：运行结束后，在 `super_trading` 的所有表中搜索测试用 Key 的字符串，结果为零。

### 前端（web/）

**技术栈与组件**

- React 19、Vite 8、TypeScript、Tailwind CSS（v4）、shadcn/ui。包管理用 pnpm。
- 基础组件（按钮、输入框、弹窗、表格等）优先使用 shadcn/ui。组件写法与样式可参考 https://astryx.atmeta.com/ 。
- shadcn 组件用 CLI 生成到 `web/src/components/ui/`。生成后可按本节约束调整，不在别处重复实现同类基础组件。
- 类名合并统一用 `cn()`（`web/src/lib/utils.ts`）。

**视觉**

- 圆角上限 8px，对应 Tailwind 的 `rounded-lg`。`--radius` 不超过 `0.5rem`，禁用 `rounded-xl` 及更大的圆角。头像、状态点、开关等圆形元素除外。
- 禁止蓝紫渐变。包括 indigo、violet、purple 与 blue 相互过渡的渐变背景、按钮和文字，以及紫色光晕、霓虹发光等同类"AI 风"配色。

**文案**

- 界面文字只写用户完成操作需要的信息：操作名、状态、数据、错误原因。
- 禁止装饰性副标题、营销口号、重复标题的说明段落和欢迎语。
- 提示文字能一句说清就不写两句。

### 接口约定

- 统一响应包：`{ "code": 0, "msg": "ok", "data": {...} }`。Go 与 Python 的对内接口都使用同一结构。
- 分页：`page`（从 1 开始）、`pageSize`（默认 20，上限 200）。
- 时间：请求与响应统一 Unix 毫秒；日期用 `YYYY-MM-DD`。
- 标的代码：股票 `600519.SH`，期货 `rb2601.SHF`（交易所后缀大写）。
- 长任务（智能分析、回测）：创建接口返回 HTTP 202 与 `jobId`。任务状态与事件写入 `trade_agent_*` 表，进度经 SSE 推送。SSE 断线后客户端带 `Last-Event-ID` 重连，从断点续传。
- 创建长任务的请求必须带 `clientRequestId`。同一用户用同一 ID 重复提交时，返回已存在的 `jobId`，不重复执行。

### 模型配置加密（account_center 服务）

- 用户与系统默认的模型 API Key 以 AES-256-GCM 加密后存入 `account_llm_config_*.api_key_cipher`（BYTEA）。
- 密文布局：`12 字节 nonce ‖ 密文 ‖ 16 字节 GCM 认证标签`。每次加密使用新的随机 nonce。
- 密钥来自环境变量 `ST_CONFIG_SECRET`，为 32 字节随机值（base64 编码）。密钥缺失或长度不是 32 字节时，account_center 拒绝启动，不使用默认值。
- `api_key_last4` 只保存末 4 位明文，用于界面展示，不能用于还原 Key。
- 明文 Key 只在 account_center 解密后，经内网 `GET /internal/account/llm-config/effective` 返回给 agent。traefik 不路由该接口，也不缓存 Key。
- 浏览器可用的接口只有本人读写：`GET /v1/account/llm-config` 返回是否已设置与末 4 位，`PUT /v1/account/llm-config` 整组覆盖保存（Key 必填，响应不回显 Key）。traefik 用精确路径匹配，`/v1/account/llm-config/effective` 不对浏览器开放。
- 保存整组覆盖：未填写的可选字段会被清空，所以前端每次保存都要求重新输入 Key。
- 模型 `base_url` 允许 `http` 与 `https`（用户自建或内网转发的接口可能只开放 http）。两者都要求解析结果为公网地址，禁止内嵌用户名与密码。

---

## 7. 验证流程（提交前必做）

```bash
# Go
goctl api validate --api api/iam/iam.api
goctl api validate --api api/account_center/account_center.api
go build ./... && go vet ./...

# Python
uv run --project services/trading_analytics ruff check services/trading_analytics
uv run --project services/trading_analytics mypy
uv run --project services/trading_analytics pytest -q

# 数据库迁移（本地，每个服务的迁移目录使用独立版本表）
goose -dir deploy/migrations/account -table goose_db_version_account postgres "$ST_DSN" up
goose -dir deploy/migrations/market  -table goose_db_version_market  postgres "$ST_DSN" up
goose -dir deploy/migrations/agent   -table goose_db_version_agent   postgres "$ST_DSN" up

# 前端
pnpm --dir web lint && pnpm --dir web build

# 服务发现连通性（本地）
curl -s http://127.0.0.1:2379/v3/kv/range \
  -X POST -d '{"key":"L3N1cGVyLXRyYWRpbmcv","range_end":"L3N1cGVyLXRyYWRpbmcw"}'
```

冒烟顺序：`etcd` → `postgres` → 数据库迁移 → `services/trading_analytics`（ingest、agent）→ `services/account_center` → `services/iam` → `traefik` → `web`。

---

## 8. 提交规范

Conventional Commits：

```
<type>(<scope>): <subject>

type: feat | fix | refactor | perf | test | docs | chore | build
scope: iam | account_center | ingest | agent | web | deploy | api
```

示例：`feat(ingest): 增加周线 K 线同步`

- 一个 PR 只做一件事。`.api` 变更与生成代码变更放在**同一提交**。
- 数据库结构变更的迁移文件，与对应服务的代码放在同一提交。
- 提交前用 `git diff` 检查 goctl 生成物（`types/`、`routes.go`）与 `.api` 一致。
- 不提交密钥、`etc/*.local.yaml`、`.env`、数据缓存文件（Parquet 目录）。

---

## 9. AI 代理行为准则

1. **先看本文件**，再动代码。
2. 服务内新增接口：改 `api/<服务>/` 下的组文件（写明 `group`，新组文件需在主文件 `import`）→ 跑 goctl → 补 `logic/<group>/`。**不要手搓 handler、routes、types**。
3. 入口新增路由：只改 `deploy/traefik/dynamic/routes.yml`，不写转发代码。修改后必须 `docker compose up -d --force-recreate traefik`，文件 provider 的热加载在本环境不可靠（已实测）。
4. 新增 Go 服务：在 `api/<svc>/` 下建主文件 `<svc>.api` 与组文件 → 生成到**独立目录**（`services/<svc>/`）。不要把两个主 `.api` 生成到同一目录。
5. 判断代码该放哪一层：
   - 浏览器入口、路由、鉴权（ForwardAuth）在 traefik（`deploy/traefik/`）与 iam（`services/iam/`）。
   - 用户、实时行情等 Go 领域规则在 `services/*/`。
   - 行情拉取、新闻取数、智能分析、回测在 `services/trading_analytics/`。
   - 放错层等于做错。
6. 不确定生成行为时，先在临时目录跑一遍 goctl 验证，再落到项目里。
7. 跨语言改动（Go ↔ Python）必须同步更新第 5 节契约与第 1 节调用白名单。
8. 不要擅自升级 go-zero 或 Go 版本（见第 3 节）。
9. 不要引入 gRPC、MQ、Redis 等新中间件。架构变更需先改本文档并经确认。
10. 数据库只用 PostgreSQL，库名 `super_trading`。表归属靠前缀（`account_`、`trade_market_`、`trade_agent_`）。不要引入 MySQL、SQLite（测试用途除外，需在用例中注明）、MongoDB 等。
11. 涉及下单、委托、持仓变更、资金划转的需求，一律停止并与用户确认。本项目不做交易下单。
12. 任务结束时报告：改了哪些 `.api` 与路由表、跑了哪些生成命令、哪些 logic 是手写的、涉及哪几个服务目录、是否有迁移文件。

---

## 10. 待定事项

- [ ] PostgreSQL 版本（建议 16）与连接池参数
- [ ] Tushare token 与 AkShare 的降级策略（Tushare 限频时是否切 AkShare）
- [ ] etcd 版本与部署方式（单节点 Docker 或内网独立机器）
- [x] agent 调用 account_center 获取自选股与模型配置：已确认放开 agent → account_center，只读，明文 Key 仅内网传输。
- [ ] 回测数据量超过单机内存时，是否改用 DuckDB 读取 Parquet（当前计划：先用 pandas）
- [ ] 前端状态管理与图表库选型
- [ ] 数据库迁移工具 goose 的版本（当前为我提议，尚未确认）
- [ ] goose 多版本表（`-table`）是否按服务拆分，验证命令中的版本表名是否采用
- [ ] SSE 写超时：go-zero 的 `WriteTimeout` 会切断长连接，需用假下游验证流式透传

