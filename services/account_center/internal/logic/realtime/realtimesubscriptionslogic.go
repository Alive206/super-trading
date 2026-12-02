package realtime

import (
	"context"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type RealtimeSubscriptionsLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRealtimeSubscriptionsLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RealtimeSubscriptionsLogic {
	return &RealtimeSubscriptionsLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RealtimeSubscriptionsLogic) RealtimeSubscriptions() (resp *types.RealtimeSubscriptionsResp, err error) {
	return &types.RealtimeSubscriptionsResp{Symbols: l.svcCtx.Realtime.Symbols()}, nil
}
