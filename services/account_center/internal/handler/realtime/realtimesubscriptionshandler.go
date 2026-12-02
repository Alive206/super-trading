package realtime

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/realtime"
	"super-trading/services/account_center/internal/svc"
)

func RealtimeSubscriptionsHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		l := realtime.NewRealtimeSubscriptionsLogic(r.Context(), svcCtx)
		resp, err := l.RealtimeSubscriptions()
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
