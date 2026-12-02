package auth

import (
	"context"
	"net/http"
	"strings"
	"time"

	"super-trading/pkg/response"
	"super-trading/services/iam/internal/svc"
	"super-trading/services/iam/internal/types"

	"github.com/golang-jwt/jwt/v4"
	"github.com/zeromicro/go-zero/core/logx"
)

type LoginLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewLoginLogic(ctx context.Context, svcCtx *svc.ServiceContext) *LoginLogic {
	return &LoginLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// Login 调用 account_center 校验账号密码，通过后签发 JWT。签发的 token 只包含 sub，角色在 verify 时查询。
func (l *LoginLogic) Login(req *types.LoginReq) (*types.LoginResp, error) {
	username := strings.TrimSpace(req.Identifier)
	if username == "" {
		username = strings.TrimSpace(req.Username)
	} else if req.Username != "" && req.Username != username {
		return nil, ErrInvalidCredentials
	}
	if username == "" || req.Password == "" {
		return nil, ErrInvalidCredentials
	}

	ident, err := verifyWithAccountCenter(l.ctx, l.svcCtx, username, req.Password)
	if err != nil {
		return nil, err
	}

	now := time.Now()
	expiresAt := now.Add(time.Duration(l.svcCtx.Config.Auth.AccessExpire) * time.Second)
	claims := jwt.MapClaims{
		"sub": ident.UserID,
		"exp": expiresAt.Unix(),
		"iat": now.Unix(),
	}
	token, err := jwt.NewWithClaims(jwt.SigningMethodHS256, claims).
		SignedString([]byte(l.svcCtx.Config.Auth.AccessSecret))
	if err != nil {
		return nil, err
	}
	return &types.LoginResp{
		Token:     token,
		ExpiresAt: expiresAt.UnixMilli(),
		UserId:    ident.UserID,
		Username:  ident.Username,
	}, nil
}

// ErrInvalidCredentials 与 account_center 返回的一致：用户名不存在与密码错误不做区分。
var ErrInvalidCredentials = response.NewCodeError(http.StatusUnauthorized, response.CodeUnauthorized, "账号或密码错误")
