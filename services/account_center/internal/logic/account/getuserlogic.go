package account

import (
	"context"
	"errors"
	"net/http"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5"
	"github.com/zeromicro/go-zero/core/logx"
)

var ErrUserNotFound = response.NewCodeError(http.StatusNotFound, response.CodeNotFound, "用户不存在")

type GetUserLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewGetUserLogic(ctx context.Context, svcCtx *svc.ServiceContext) *GetUserLogic {
	return &GetUserLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// GetUser 按 ID 返回用户 ID 与用户名。只读，不返回密码哈希。
func (l *GetUserLogic) GetUser(req *types.GetUserReq) (*types.GetUserResp, error) {
	if req.Id <= 0 {
		return nil, ErrUserNotFound
	}
	var resp types.GetUserResp
	err := l.svcCtx.DB.QueryRow(l.ctx,
		`SELECT id, username FROM account_user WHERE id = $1`, req.Id,
	).Scan(&resp.UserId, &resp.Username)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrUserNotFound
	}
	if err != nil {
		return nil, err
	}
	return &resp, nil
}
