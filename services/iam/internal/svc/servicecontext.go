package svc

import (
	"context"
	"fmt"

	"super-trading/pkg/discovery"
	"super-trading/services/iam/internal/config"

	"github.com/jackc/pgx/v5/pgxpool"
)

// accountCenterService 是 etcd 中 account_center 服务的 key 前缀。
const accountCenterService = "/super-trading/account_center"

type ServiceContext struct {
	Config config.Config
	DB     *pgxpool.Pool
	// AccountCenter 轮询 etcd 中 account_center 的实例地址，请求路径上不连接 etcd。
	AccountCenter *discovery.Balancer
}

func NewServiceContext(c config.Config) (*ServiceContext, error) {
	if c.Auth.AccessSecret == "" {
		return nil, fmt.Errorf("iam: Auth.AccessSecret is empty")
	}
	if c.InternalSecret == "" {
		return nil, fmt.Errorf("iam: InternalSecret is empty")
	}

	pool, err := pgxpool.New(context.Background(), c.DSN)
	if err != nil {
		return nil, fmt.Errorf("iam: open postgres pool: %w", err)
	}

	accountCenter := discovery.NewBalancer()
	if err := discovery.Watch(c.Etcd.Endpoints, accountCenterService, accountCenter.Update); err != nil {
		pool.Close()
		return nil, fmt.Errorf("iam: watch account_center: %w", err)
	}

	return &ServiceContext{Config: c, DB: pool, AccountCenter: accountCenter}, nil
}
