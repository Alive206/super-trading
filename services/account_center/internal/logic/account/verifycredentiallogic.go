package account

import (
	"context"
	"errors"
	"net/http"
	"strings"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5"
	"github.com/zeromicro/go-zero/core/logx"
	"golang.org/x/crypto/bcrypt"
)

// ErrInvalidCredentials 在用户名不存在与密码错误时返回同一个值，避免泄露账号是否存在。
var ErrInvalidCredentials = response.NewCodeError(http.StatusUnauthorized, response.CodeUnauthorized, "账号或密码错误")

type VerifyCredentialLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewVerifyCredentialLogic(ctx context.Context, svcCtx *svc.ServiceContext) *VerifyCredentialLogic {
	return &VerifyCredentialLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// VerifyCredential 校验账号密码，成功返回用户 ID 与用户名。只读，不写数据库。
func (l *VerifyCredentialLogic) VerifyCredential(req *types.VerifyCredentialReq) (*types.VerifyCredentialResp, error) {
	username := strings.TrimSpace(req.Identifier)
	if username == "" {
		username = strings.TrimSpace(req.Username)
	} else if req.Username != "" && req.Username != username {
		return nil, ErrInvalidCredentials
	}
	if username == "" || req.Password == "" {
		return nil, ErrInvalidCredentials
	}

	var (
		userID    int64
		hash      string
		canonical string
	)
	err := l.svcCtx.DB.QueryRow(l.ctx,
		`SELECT id, password_hash, username FROM account_user WHERE registration_pending=false AND (username = $1 OR lower(email) = lower($1)) ORDER BY (username=$1) DESC LIMIT 1`, username,
	).Scan(&userID, &hash, &canonical)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrInvalidCredentials
	}
	if err != nil {
		return nil, err
	}
	if err := bcrypt.CompareHashAndPassword([]byte(hash), []byte(req.Password)); err != nil {
		return nil, ErrInvalidCredentials
	}
	return &types.VerifyCredentialResp{UserId: userID, Username: canonical}, nil
}
