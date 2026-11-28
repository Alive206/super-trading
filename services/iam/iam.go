package main

import (
	"context"
	"flag"
	"fmt"

	"super-trading/pkg/discovery"
	"super-trading/pkg/internalauth"
	"super-trading/pkg/response"
	"super-trading/services/iam/internal/config"
	"super-trading/services/iam/internal/handler"
	"super-trading/services/iam/internal/svc"

	"github.com/zeromicro/go-zero/core/conf"
	"github.com/zeromicro/go-zero/core/logx"
	"github.com/zeromicro/go-zero/rest"
	"github.com/zeromicro/go-zero/rest/httpx"
)

var configFile = flag.String("f", "etc/iam-api.yaml", "the config file")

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

	// iam 的所有路由都在 /internal/iam 下，只接受 traefik 与内网服务调用。
	server.Use(internalauth.Middleware(c.InternalSecret))

	svcCtx, err := svc.NewServiceContext(c)
	logx.Must(err)
	defer svcCtx.DB.Close()
	handler.RegisterHandlers(server, svcCtx)

	registrar := discovery.NewRegistrar(c.Etcd.Endpoints, c.Etcd.Key, c.Etcd.Advertise)
	if err := registrar.Start(); err != nil {
		logx.Must(err)
	}
	defer registrar.Stop()

	fmt.Printf("Starting server at %s:%d...\n", c.Host, c.Port)
	server.Start()
}
