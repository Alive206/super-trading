package profile

import (
	"context"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type SetEmailLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewSetEmailLogic(ctx context.Context, svcCtx *svc.ServiceContext) *SetEmailLogic {
	return &SetEmailLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *SetEmailLogic) SetEmail(req *types.SetEmailReq) (resp *types.EmailActionResp, err error) {
	if err = checkPassword(l.ctx, l.svcCtx, req.UserId, req.Password); err != nil {
		return nil, err
	}
	if err = RequestEmail(l.ctx, l.svcCtx, req.UserId, req.Email); err != nil {
		return nil, err
	}
	return &types.EmailActionResp{Message: "验证邮件已加入发送队列"}, nil
}
