package profile_test

import (
	"bytes"
	"context"
	"crypto/sha256"
	"os"
	"testing"

	"github.com/jackc/pgx/v5/pgxpool"
	"super-trading/pkg/mailer"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/logic/account"
	"super-trading/services/account_center/internal/logic/profile"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func TestEmailLifecycleWithPostgres(t *testing.T) {
	dsn := os.Getenv("ST_TEST_DSN")
	if dsn == "" {
		t.Skip("ST_TEST_DSN not set")
	}
	ctx := context.Background()
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(pool.Close)
	_, err = pool.Exec(ctx, `DELETE FROM account_user WHERE username IN ('email-integration-one','email-integration-two')`)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_, _ = pool.Exec(ctx, `DELETE FROM account_user WHERE username IN ('email-integration-one','email-integration-two')`)
	})
	s := &svc.ServiceContext{DB: pool, ConfigKey: bytes.Repeat([]byte{7}, 32), Mail: &mailer.Sender{Host: "unused.invalid", From: "test@example.com", PublicURL: "https://example.com"}}
	registration := account.NewRegisterLogic(ctx, s)
	first, err := registration.Register(&types.RegisterReq{Username: "email-integration-one", Password: "integration-test-password", Email: "Identity@Example.com"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = registration.Register(&types.RegisterReq{Username: "email-integration-two", Password: "integration-test-password"}); err == nil {
		t.Fatal("registration without email accepted")
	}
	second, err := registration.Register(&types.RegisterReq{Username: "email-integration-two", Password: "integration-test-password", Email: "second@example.com"})
	if err != nil {
		t.Fatal(err)
	}
	get := profile.NewGetProfileLogic(ctx, s)
	before, err := get.GetProfile(&types.ProfileReq{UserId: first.UserId})
	if err != nil {
		t.Fatal(err)
	}
	if before.EmailVerified || before.PendingEmail != "identity@example.com" {
		t.Fatalf("unexpected pending: %+v", before)
	}
	credentials := account.NewVerifyCredentialLogic(ctx, s)
	if _, err = credentials.VerifyCredential(&types.VerifyCredentialReq{Username: first.Username, Password: "integration-test-password"}); err == nil {
		t.Fatal("pending registration authenticated by username")
	}
	if _, err = registration.Register(&types.RegisterReq{Username: first.Username, Password: "integration-test-password", Email: "identity@example.com"}); err == nil {
		t.Fatal("registration resend cooldown bypassed")
	}
	if _, err = pool.Exec(ctx, `UPDATE account_email_verification SET created_at=now()-interval '61 seconds',expires_at=now()-interval '1 second' WHERE user_id=$1`, first.UserId); err != nil {
		t.Fatal(err)
	}
	if _, err = registration.Register(&types.RegisterReq{Username: first.Username, Password: "wrong-password", Email: "identity@example.com"}); err == nil {
		t.Fatal("pending registration taken over with wrong password")
	}
	if _, err = registration.Register(&types.RegisterReq{Username: first.Username, Password: "integration-test-password", Email: "other@example.com"}); err == nil {
		t.Fatal("pending registration taken over with another email")
	}
	if _, err = registration.Register(&types.RegisterReq{Username: first.Username, Password: "integration-test-password", Email: "identity@example.com"}); err != nil {
		t.Fatalf("expired registration cannot resend: %v", err)
	}
	if _, err = credentials.VerifyCredential(&types.VerifyCredentialReq{Identifier: "identity@example.com", Password: "integration-test-password"}); err == nil {
		t.Fatal("unverified email authenticated")
	}
	var encrypted, hash []byte
	if err = pool.QueryRow(ctx, `SELECT token_cipher,token_hash FROM account_email_verification WHERE user_id=$1`, first.UserId).Scan(&encrypted, &hash); err != nil {
		t.Fatal(err)
	}
	token, err := domain.Decrypt(s.ConfigKey, encrypted)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(encrypted, token) || bytes.Contains(hash, token) {
		t.Fatal("plaintext token persisted")
	}
	expected := sha256.Sum256(token)
	if !bytes.Equal(hash, expected[:]) {
		t.Fatal("token digest mismatch")
	}
	verify := profile.NewVerifyEmailLogic(ctx, s)
	if _, err = verify.VerifyEmail(&types.EmailVerifyReq{Token: string(token)}); err != nil {
		t.Fatal(err)
	}
	if _, err = verify.VerifyEmail(&types.EmailVerifyReq{Token: string(token)}); err == nil {
		t.Fatal("token replay accepted")
	}
	identity, err := credentials.VerifyCredential(&types.VerifyCredentialReq{Identifier: "IDENTITY@EXAMPLE.COM", Password: "integration-test-password"})
	if err != nil || identity.Username != "email-integration-one" {
		t.Fatalf("email login failed: %v", err)
	}
	if _, err = credentials.VerifyCredential(&types.VerifyCredentialReq{Username: first.Username, Password: "integration-test-password"}); err != nil {
		t.Fatalf("verified registration cannot login by username: %v", err)
	}
	// Accounts created before mandatory email registration retain login access.
	if _, err = pool.Exec(ctx, `UPDATE account_user SET registration_pending=false WHERE id=$1`, second.UserId); err != nil {
		t.Fatal(err)
	}
	if _, err = credentials.VerifyCredential(&types.VerifyCredentialReq{Username: second.Username, Password: "integration-test-password"}); err != nil {
		t.Fatalf("legacy account login blocked: %v", err)
	}
	if _, err = profile.NewSetEmailLogic(ctx, s).SetEmail(&types.SetEmailReq{UserId: second.UserId, Email: "identity@example.com", Password: "integration-test-password"}); err == nil {
		t.Fatal("duplicate verified email accepted")
	}
	if _, err = profile.NewSetEmailLogic(ctx, s).SetEmail(&types.SetEmailReq{UserId: first.UserId, Email: "next@example.com", Password: "wrong"}); err == nil {
		t.Fatal("email changed without valid password")
	}
	if _, err = profile.NewSetEmailLogic(ctx, s).SetEmail(&types.SetEmailReq{UserId: first.UserId, Email: "next@example.com", Password: "integration-test-password"}); err != nil {
		t.Fatal(err)
	}
	if _, err = profile.NewResendEmailLogic(ctx, s).ResendEmail(&types.ProfileReq{UserId: first.UserId}); err == nil {
		t.Fatal("resend cooldown bypassed")
	}
	after, err := get.GetProfile(&types.ProfileReq{UserId: first.UserId})
	if err != nil {
		t.Fatal(err)
	}
	if after.Email != "identity@example.com" || after.PendingEmail != "next@example.com" {
		t.Fatalf("old email changed before verification: %+v", after)
	}
	if err = pool.QueryRow(ctx, `SELECT token_cipher FROM account_email_verification WHERE user_id=$1`, first.UserId).Scan(&encrypted); err != nil {
		t.Fatal(err)
	}
	token, err = domain.Decrypt(s.ConfigKey, encrypted)
	if err != nil {
		t.Fatal(err)
	}
	_, _ = pool.Exec(ctx, `UPDATE account_email_verification SET expires_at=now()-interval '1 minute' WHERE user_id=$1`, first.UserId)
	if _, err = verify.VerifyEmail(&types.EmailVerifyReq{Token: string(token)}); err == nil {
		t.Fatal("expired token accepted")
	}
}
