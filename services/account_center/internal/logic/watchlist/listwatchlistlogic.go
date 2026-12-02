package watchlist

import (
	"context"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type ListWatchlistLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewListWatchlistLogic(ctx context.Context, svcCtx *svc.ServiceContext) *ListWatchlistLogic {
	return &ListWatchlistLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *ListWatchlistLogic) ListWatchlist(req *types.WatchlistReq) (*types.WatchlistResp, error) {
	rows, err := l.svcCtx.DB.Query(l.ctx,
		`SELECT symbol, reason, position FROM account_watchlist WHERE user_id = $1 ORDER BY position, created_at, symbol`, req.UserId)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	symbols := make([]string, 0)
	items := make([]types.WatchlistItem, 0)
	for rows.Next() {
		var item types.WatchlistItem
		if err := rows.Scan(&item.Symbol, &item.Reason, &item.Position); err != nil {
			return nil, err
		}
		symbols = append(symbols, item.Symbol)
		items = append(items, item)
	}
	return &types.WatchlistResp{Symbols: symbols, Items: items}, rows.Err()
}
