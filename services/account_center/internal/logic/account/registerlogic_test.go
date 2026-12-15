package account

import (
	"context"
	"testing"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func TestRegistrationRequiresEmailAndMailer(t *testing.T) {
	l := NewRegisterLogic(context.Background(), &svc.ServiceContext{})
	for _, email := range []string{"", "   ", "invalid", "valid@example.com"} {
		t.Run(email, func(t *testing.T) {
			_, err := l.Register(&types.RegisterReq{Username: "new-user", Password: "test-password", Email: email})
			if err == nil {
				t.Fatal("registration accepted without a valid email and configured mailer")
			}
		})
	}
}
