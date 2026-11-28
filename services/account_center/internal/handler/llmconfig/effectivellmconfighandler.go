package llmconfig

import (
	"net/http"

	"github.com/zeromicro/go-zero/rest/httpx"
	"super-trading/services/account_center/internal/logic/llmconfig"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func EffectiveLLMConfigHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var req types.EffectiveLLMConfigReq
		if err := httpx.Parse(r, &req); err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
			return
		}

		l := llmconfig.NewEffectiveLLMConfigLogic(r.Context(), svcCtx)
		resp, err := l.EffectiveLLMConfig(&req)
		if err != nil {
			httpx.ErrorCtx(r.Context(), w, err)
		} else {
			httpx.OkJsonCtx(r.Context(), w, resp)
		}
	}
}
