package watchlist

import (
	"context"
	"net/http"
	"regexp"
	"strings"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

var symbolPattern = regexp.MustCompile(`^\d{6}\.(SH|SZ|BJ)$`)

type AddWatchlistLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewAddWatchlistLogic(ctx context.Context, svcCtx *svc.ServiceContext) *AddWatchlistLogic {
	return &AddWatchlistLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *AddWatchlistLogic) AddWatchlist(req *types.AddWatchReq) (*types.WatchlistResp, error) {
	symbol := strings.ToUpper(strings.TrimSpace(req.Symbol))
	if !symbolPattern.MatchString(symbol) {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "标的代码格式应为 600519.SH")
	}
	_, err := l.svcCtx.DB.Exec(l.ctx,
		`INSERT INTO account_watchlist (user_id, symbol) VALUES ($1, $2) ON CONFLICT DO NOTHING`,
		req.UserId, symbol)
	if err != nil {
		return nil, err
	}
	return NewListWatchlistLogic(l.ctx, l.svcCtx).ListWatchlist(&types.WatchlistReq{UserId: req.UserId})
}
