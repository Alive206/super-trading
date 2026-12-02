package watchlist

import (
	"context"
	"net/http"
	"strings"
	"super-trading/pkg/response"
	"unicode/utf8"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type UpdateWatchlistLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewUpdateWatchlistLogic(ctx context.Context, svcCtx *svc.ServiceContext) *UpdateWatchlistLogic {
	return &UpdateWatchlistLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *UpdateWatchlistLogic) UpdateWatchlist(req *types.UpdateWatchReq) (resp *types.WatchlistResp, err error) {
	symbol := strings.ToUpper(strings.TrimSpace(req.Symbol))
	reason := strings.TrimSpace(req.Reason)
	if !symbolPattern.MatchString(symbol) || utf8.RuneCountInString(reason) > 128 {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "代码格式错误或自选理由超过128字")
	}
	result, err := l.svcCtx.DB.Exec(l.ctx, `UPDATE account_watchlist SET reason=$3 WHERE user_id=$1 AND symbol=$2`, req.UserId, symbol, reason)
	if err != nil {
		return nil, err
	}
	if result.RowsAffected() == 0 {
		return nil, response.NewCodeError(http.StatusNotFound, response.CodeNotFound, "自选股不存在")
	}
	return NewListWatchlistLogic(l.ctx, l.svcCtx).ListWatchlist(&types.WatchlistReq{UserId: req.UserId})
}
