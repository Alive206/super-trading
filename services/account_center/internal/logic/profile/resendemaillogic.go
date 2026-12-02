package profile

import (
	"context"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type ResendEmailLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewResendEmailLogic(ctx context.Context, svcCtx *svc.ServiceContext) *ResendEmailLogic {
	return &ResendEmailLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *ResendEmailLogic) ResendEmail(req *types.ProfileReq) (resp *types.EmailActionResp, err error) {
	r, err := getProfile(l.ctx, l.svcCtx, req.UserId)
	if err != nil {
		return nil, err
	}
	if r.PendingEmail == "" {
		return nil, bad("没有待验证邮箱，请重新填写邮箱")
	}
	if err = RequestEmail(l.ctx, l.svcCtx, req.UserId, r.PendingEmail); err != nil {
		return nil, err
	}
	return &types.EmailActionResp{Message: "验证邮件已加入发送队列"}, nil
}
