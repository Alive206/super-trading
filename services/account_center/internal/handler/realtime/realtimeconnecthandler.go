package realtime

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/realtime"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func RealtimeConnectHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.RealtimeConnectReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := realtime.NewRealtimeConnectLogic(r.Context(), svcCtx)
		l.RealtimeConnect(w, r, &req)
	}
}
