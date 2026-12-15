package profile

import (
	"context"
	"crypto/sha256"
	"errors"

	"github.com/jackc/pgx/v5/pgconn"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type VerifyEmailLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewVerifyEmailLogic(ctx context.Context, svcCtx *svc.ServiceContext) *VerifyEmailLogic {
	return &VerifyEmailLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *VerifyEmailLogic) VerifyEmail(req *types.EmailVerifyReq) (resp *types.EmailActionResp, err error) {
	if len(req.Token) != 64 {
		return nil, bad("验证链接无效或已过期")
	}
	hash := sha256.Sum256([]byte(req.Token))
	tx, err := l.svcCtx.DB.Begin(l.ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(l.ctx)
	var id int64
	var email string
	// Binding and token consumption lock the user before verification to avoid deadlocks.
	err = tx.QueryRow(l.ctx, `SELECT user_id FROM account_email_verification WHERE token_hash=$1 AND expires_at>now()`, hash[:]).Scan(&id)
	if err != nil {
		return nil, bad("验证链接无效或已过期")
	}
	var locked int64
	if err = tx.QueryRow(l.ctx, `SELECT id FROM account_user WHERE id=$1 FOR UPDATE`, id).Scan(&locked); err != nil {
		return nil, err
	}
	err = tx.QueryRow(l.ctx, `SELECT user_id,email FROM account_email_verification WHERE token_hash=$1 AND expires_at>now() FOR UPDATE`, hash[:]).Scan(&id, &email)
	if err != nil {
		return nil, bad("验证链接无效或已过期")
	}
	var collision bool
	if err = tx.QueryRow(l.ctx, `SELECT EXISTS(SELECT 1 FROM account_user WHERE lower(username)=$1 AND id<>$2)`, email, id).Scan(&collision); err != nil {
		return nil, err
	}
	if collision {
		return nil, bad("该邮箱无法绑定，请使用其他邮箱")
	}
	_, err = tx.Exec(l.ctx, `UPDATE account_user SET email=$1,email_version=email_version+1,registration_pending=false WHERE id=$2`, email, id)
	if err != nil {
		var p *pgconn.PgError
		if errors.As(err, &p) && p.Code == "23505" {
			return nil, bad("该邮箱无法绑定，请使用其他邮箱")
		}
		return nil, err
	}
	if _, err = tx.Exec(l.ctx, `DELETE FROM account_email_verification WHERE user_id=$1`, id); err != nil {
		return nil, err
	}
	if err = tx.Commit(l.ctx); err != nil {
		return nil, err
	}
	return &types.EmailActionResp{Message: "邮箱验证成功，可用于登录和邮件通知"}, nil
}
