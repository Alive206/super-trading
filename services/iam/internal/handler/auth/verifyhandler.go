package auth

import (
	"net/http"
	"strconv"
	"strings"

	"super-trading/services/iam/internal/logic/auth"
	"super-trading/services/iam/internal/svc"
	"super-trading/services/iam/internal/types"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// 身份头名称。traefik 的 authResponseHeaders 按这些名字把它们复制到转发请求上。
const (
	headerUserID   = "X-User-Id"
	headerUsername = "X-Username"
	headerRoles    = "X-Roles"
)

func VerifyHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.VerifyReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := auth.NewVerifyLogic(r.Context(), svcCtx)
		resp, err := l.Verify(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		// ForwardAuth 只读响应头，身份写在头里。JSON body 不会被 traefik 转给下游。
		w.Header().Set(headerUserID, strconv.FormatInt(resp.UserId, 10))
		w.Header().Set(headerUsername, resp.Username)
		w.Header().Set(headerRoles, strings.Join(resp.Roles, ","))
		httpx.OkJsonCtx(r.Context(), w, resp)
	}
}
