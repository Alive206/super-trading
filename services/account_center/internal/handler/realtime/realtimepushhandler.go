package realtime

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/realtime"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func RealtimePushHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.RealtimePushReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := realtime.NewRealtimePushLogic(r.Context(), svcCtx)
		resp, err := l.RealtimePush(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
