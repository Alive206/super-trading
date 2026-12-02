package main

import (
	"context"
	"flag"
	"fmt"

	"super-trading/pkg/discovery"
	"super-trading/pkg/internalauth"
	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/config"
	"super-trading/services/account_center/internal/handler"
	"super-trading/services/account_center/internal/logic/profile"
	"super-trading/services/account_center/internal/svc"

	"github.com/zeromicro/go-zero/core/conf"
	"github.com/zeromicro/go-zero/core/logx"
	"github.com/zeromicro/go-zero/rest"
	"github.com/zeromicro/go-zero/rest/httpx"
)

var configFile = flag.String("f", "etc/accountcenter-api.yaml", "the config file")

func main() {
	flag.Parse()

	var c config.Config
	conf.MustLoad(*configFile, &c, conf.UseEnv())

	httpx.SetOkHandler(func(_ context.Context, v any) any { return response.OK(v) })
	httpx.SetErrorHandlerCtx(func(ctx context.Context, err error) (int, any) {
		return response.Fail(ctx, err)
	})

	server := rest.MustNewServer(c.RestConf)
	defer server.Stop()

	// account_center 的所有路由都在 /internal/account 下，只接受内网调用。
	// 每个请求都必须携带 traefik、iam、agent 共享的 X-Internal-Secret。
	server.Use(internalauth.Middleware(c.InternalSecret))

	ctx := svc.NewServiceContext(c)
	mailCtx, cancelMail := context.WithCancel(context.Background())
	defer cancelMail()
	go profile.RunEmailOutbox(mailCtx, ctx)
	defer ctx.DB.Close()
	defer ctx.Realtime.Close()
	handler.RegisterHandlers(server, ctx)

	registrar := discovery.NewRegistrar(c.Etcd.Endpoints, c.Etcd.Key, c.Etcd.Advertise)
	if err := registrar.Start(); err != nil {
		logx.Must(err)
	}
	defer registrar.Stop()

	fmt.Printf("Starting server at %s:%d...\n", c.Host, c.Port)
	server.Start()
}
