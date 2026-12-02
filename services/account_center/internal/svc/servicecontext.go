package svc

import (
	"context"
	"fmt"
	"super-trading/pkg/mailer"

	"super-trading/services/account_center/internal/config"
	"super-trading/services/account_center/internal/domain"

	"github.com/jackc/pgx/v5/pgxpool"
)

type ServiceContext struct {
	Config config.Config
	DB     *pgxpool.Pool
	// ConfigKey 是模型 API Key 的 AES-256 主密钥，启动时校验长度，不合法则拒绝启动。
	ConfigKey []byte
	Realtime  *domain.RealtimeHub
	Mail      *mailer.Sender
}

func NewServiceContext(c config.Config) *ServiceContext {
	key, err := domain.ParseConfigSecret(c.ConfigSecret)
	if err != nil {
		// 密钥错误时拒绝启动。不能用默认值运行，否则加密形同虚设。
		panic(fmt.Sprintf("user: %v", err))
	}
	pool, err := pgxpool.New(context.Background(), c.DSN)
	if err != nil {
		panic(fmt.Sprintf("user: open postgres pool: %v", err))
	}
	return &ServiceContext{
		Config:    c,
		DB:        pool,
		ConfigKey: key,
		Realtime:  domain.NewRealtimeHub(),
		Mail:      mailer.FromEnv(),
	}
}
