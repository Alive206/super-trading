package watchlist

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/watchlist"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func ReorderWatchlistHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.ReorderWatchReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := watchlist.NewReorderWatchlistLogic(r.Context(), svcCtx)
		resp, err := l.ReorderWatchlist(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
