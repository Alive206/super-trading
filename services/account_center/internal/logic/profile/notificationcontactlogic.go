package profile

import (
	"context"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type NotificationContactLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewNotificationContactLogic(ctx context.Context, svcCtx *svc.ServiceContext) *NotificationContactLogic {
	return &NotificationContactLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *NotificationContactLogic) NotificationContact(req *types.ProfileReq) (resp *types.ProfileResp, err error) {
	r, err := getProfile(l.ctx, l.svcCtx, req.UserId)
	if r != nil {
		r.PendingEmail = ""
	}
	return r, err
}
