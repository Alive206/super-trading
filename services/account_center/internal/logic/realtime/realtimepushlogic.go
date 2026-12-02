package realtime

import (
	"context"
	"super-trading/pkg/response"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type RealtimePushLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRealtimePushLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RealtimePushLogic {
	return &RealtimePushLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RealtimePushLogic) RealtimePush(req *types.RealtimePushReq) (resp *types.RealtimePushResp, err error) {
	if len(req.Snapshots) > 200 {
		return nil, response.NewCodeError(400, response.CodeBadRequest, "单批最多200条行情快照")
	}
	return &types.RealtimePushResp{Accepted: l.svcCtx.Realtime.Publish(req.Snapshots)}, nil
}
