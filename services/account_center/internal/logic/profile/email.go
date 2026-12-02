package profile

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"time"

	"github.com/jackc/pgx/v5"
	"golang.org/x/crypto/bcrypt"
	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func bad(msg string) error {
	return response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, msg)
}

func getProfile(ctx context.Context, s *svc.ServiceContext, userID int64) (*types.ProfileResp, error) {
	if userID <= 0 {
		return nil, bad("请先登录")
	}
	r := &types.ProfileResp{MailAvailable: s.Mail.Available()}
	err := s.DB.QueryRow(ctx, `SELECT username, COALESCE(email,''), email_version,
		COALESCE((SELECT email FROM account_email_verification v WHERE v.user_id=u.id AND expires_at>now()),'')
		FROM account_user u WHERE id=$1`, userID).Scan(&r.Username, &r.Email, &r.EmailVersion, &r.PendingEmail)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, bad("用户不存在")
	}
	r.EmailVerified = r.Email != ""
	return r, err
}

// RequestEmail saves the verification outbox atomically. The token is encrypted until delivered.
func RequestEmail(ctx context.Context, s *svc.ServiceContext, userID int64, email string) error {
	tx, err := s.DB.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if err = QueueEmail(ctx, s, tx, userID, email); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// QueueEmail participates in the registration/binding transaction.
func QueueEmail(ctx context.Context, s *svc.ServiceContext, tx pgx.Tx, userID int64, email string) error {
	value, valid := domain.NormalizeEmail(email)
	if !valid {
		return bad("邮箱格式错误")
	}
	if !s.Mail.Available() {
		return bad("邮件服务尚未配置")
	}
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return err
	}
	token := hex.EncodeToString(buf)
	hash := sha256.Sum256([]byte(token))
	cipher, err := domain.Encrypt(s.ConfigKey, []byte(token))
	if err != nil {
		return err
	}
	var locked int64
	if err = tx.QueryRow(ctx, `SELECT id FROM account_user WHERE id=$1 FOR UPDATE`, userID).Scan(&locked); err != nil {
		return err
	}
	var occupied bool
	err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM account_user WHERE
		(lower(email)=$1 AND id<>$2) OR (lower(username)=$1 AND id<>$2))`, value, userID).Scan(&occupied)
	if err != nil {
		return err
	}
	if occupied {
		return bad("该邮箱无法绑定，请使用其他邮箱")
	}
	var recent bool
	err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM account_email_verification WHERE user_id=$1 AND created_at>now()-interval '60 seconds')`, userID).Scan(&recent)
	if err != nil {
		return err
	}
	if recent {
		return bad("请在60秒后重试")
	}
	_, err = tx.Exec(ctx, `INSERT INTO account_email_verification(user_id,email,token_hash,token_cipher,expires_at)
		VALUES($1,$2,$3,$4,now()+interval '30 minutes') ON CONFLICT(user_id) DO UPDATE SET
		email=EXCLUDED.email, token_hash=EXCLUDED.token_hash, token_cipher=EXCLUDED.token_cipher,
		expires_at=EXCLUDED.expires_at, created_at=now(), sent_at=NULL, attempts=0, next_attempt_at=now()`, userID, value, hash[:], cipher)
	if err != nil {
		return err
	}
	return nil
}

func checkPassword(ctx context.Context, s *svc.ServiceContext, userID int64, password string) error {
	var hash string
	if err := s.DB.QueryRow(ctx, `SELECT password_hash FROM account_user WHERE id=$1`, userID).Scan(&hash); err != nil {
		return bad("账号或密码错误")
	}
	if bcrypt.CompareHashAndPassword([]byte(hash), []byte(password)) != nil {
		return bad("账号或密码错误")
	}
	return nil
}

// RunEmailOutbox runs only in account_center. No token, recipient or SMTP errors are logged.
func RunEmailOutbox(ctx context.Context, s *svc.ServiceContext) {
	ticker := time.NewTicker(10 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			if s.Mail.Available() {
				sendPending(ctx, s)
			}
		}
	}
}

func sendPending(ctx context.Context, s *svc.ServiceContext) {
	// Lease before network I/O; a crash can retry the same stable Message-ID.
	var userID int64
	var email string
	var cipher, hash []byte
	err := s.DB.QueryRow(ctx, `UPDATE account_email_verification SET attempts=attempts+1,
		next_attempt_at=now()+interval '2 minutes' WHERE user_id=(SELECT user_id FROM account_email_verification
		WHERE sent_at IS NULL AND expires_at>now() AND attempts<5 AND next_attempt_at<=now()
		ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING user_id,email,token_cipher,token_hash`).Scan(&userID, &email, &cipher, &hash)
	if err != nil {
		return
	}
	token, err := domain.Decrypt(s.ConfigKey, cipher)
	if err != nil {
		return
	}
	link := s.Mail.PublicURL + "/verify-email#token=" + url.QueryEscape(string(token))
	err = s.Mail.Send(ctx, email, "验证邮箱", "请在30分钟内打开链接并确认验证邮箱：\n"+link, fmt.Sprintf("verify-%x", hash[:12]))
	if err == nil {
		_, _ = s.DB.Exec(ctx, `UPDATE account_email_verification SET sent_at=now(),token_cipher=''::bytea WHERE user_id=$1 AND token_hash=$2`, userID, hash)
	}
}
