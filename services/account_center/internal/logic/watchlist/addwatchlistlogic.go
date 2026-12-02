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
	tx, err := l.svcCtx.DB.Begin(l.ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(l.ctx)
	if _, err = tx.Exec(l.ctx, `SELECT id FROM account_user WHERE id=$1 FOR UPDATE`, req.UserId); err != nil {
		return nil, err
	}
	_, err = tx.Exec(l.ctx,
		`INSERT INTO account_watchlist (user_id, symbol, position) SELECT $1, $2, COALESCE(MAX(position),0)+1 FROM account_watchlist WHERE user_id=$1 ON CONFLICT DO NOTHING`,
		req.UserId, symbol)
	if err != nil {
		return nil, err
	}
	if err = tx.Commit(l.ctx); err != nil {
		return nil, err
	}
	return NewListWatchlistLogic(l.ctx, l.svcCtx).ListWatchlist(&types.WatchlistReq{UserId: req.UserId})
}
