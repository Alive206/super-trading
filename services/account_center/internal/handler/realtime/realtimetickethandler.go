package realtime

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/realtime"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func RealtimeTicketHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.RealtimeTicketReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := realtime.NewRealtimeTicketLogic(r.Context(), svcCtx)
		resp, err := l.RealtimeTicket(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
