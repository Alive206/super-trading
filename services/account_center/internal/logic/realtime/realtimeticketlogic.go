package realtime

import (
	"context"
	"super-trading/pkg/response"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type RealtimeTicketLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRealtimeTicketLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RealtimeTicketLogic {
	return &RealtimeTicketLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RealtimeTicketLogic) RealtimeTicket(req *types.RealtimeTicketReq) (resp *types.RealtimeTicketResp, err error) {
	if req.UserId <= 0 {
		return nil, response.NewCodeError(401, response.CodeUnauthorized, "请先登录")
	}
	ticket, expires, err := l.svcCtx.Realtime.Ticket(req.UserId)
	if err != nil {
		return nil, response.NewCodeError(429, 42900, "行情连接凭证暂不可用，请稍后重试")
	}
	return &types.RealtimeTicketResp{Ticket: ticket, ExpiresAt: expires}, nil
}
