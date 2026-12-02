package account

import (
	"context"
	"errors"
	"net/http"
	"strings"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/logic/profile"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5/pgconn"
	"github.com/zeromicro/go-zero/core/logx"
	"golang.org/x/crypto/bcrypt"
)

type RegisterLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRegisterLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RegisterLogic {
	return &RegisterLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RegisterLogic) Register(req *types.RegisterReq) (*types.RegisterResp, error) {
	username := strings.TrimSpace(req.Username)
	if len(username) < 3 || len(username) > 32 || strings.Contains(username, "@") {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "用户名长度须为 3 到 32 个字符")
	}
	if req.Email != "" {
		if _, valid := domain.NormalizeEmail(req.Email); !valid {
			return nil, response.NewCodeError(400, 40000, "邮箱格式错误")
		}
		if !l.svcCtx.Mail.Available() {
			return nil, response.NewCodeError(400, 40000, "邮件服务尚未配置，可先不填写邮箱")
		}
	}
	if len(req.Password) < 8 || len(req.Password) > 72 {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "密码长度须为 8 到 72 个字符")
	}

	hash, err := bcrypt.GenerateFromPassword([]byte(req.Password), bcrypt.DefaultCost)
	if err != nil {
		return nil, err
	}

	var userID int64
	tx, err := l.svcCtx.DB.Begin(l.ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(l.ctx)
	err = tx.QueryRow(l.ctx,
		`INSERT INTO account_user (username, password_hash) VALUES ($1, $2) RETURNING id`,
		username, string(hash),
	).Scan(&userID)
	if err != nil {
		if isUniqueViolation(err) {
			return nil, ErrUsernameTaken
		}

		return nil, err
	}
	if req.Email != "" {
		if err = profile.QueueEmail(l.ctx, l.svcCtx, tx, userID, req.Email); err != nil {
			return nil, err
		}
	}
	if err = tx.Commit(l.ctx); err != nil {
		return nil, err
	}
	return &types.RegisterResp{UserId: userID, Username: username}, nil
}

var ErrUsernameTaken = response.NewCodeError(http.StatusConflict, response.CodeConflict, "用户名已存在")

func isUniqueViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23505"
}
