package account

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/account"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func VerifyCredentialHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.VerifyCredentialReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := account.NewVerifyCredentialLogic(r.Context(), svcCtx)
		resp, err := l.VerifyCredential(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
