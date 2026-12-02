package watchlist

import (
	"context"
	"strings"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type RemoveWatchlistLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRemoveWatchlistLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RemoveWatchlistLogic {
	return &RemoveWatchlistLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RemoveWatchlistLogic) RemoveWatchlist(req *types.RemoveWatchReq) (*types.WatchlistResp, error) {
	symbol := strings.ToUpper(strings.TrimSpace(req.Symbol))
	tx, err := l.svcCtx.DB.Begin(l.ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(l.ctx)
	if _, err = tx.Exec(l.ctx, `SELECT id FROM account_user WHERE id=$1 FOR UPDATE`, req.UserId); err != nil {
		return nil, err
	}
	_, err = tx.Exec(l.ctx,
		`DELETE FROM account_watchlist WHERE user_id = $1 AND symbol = $2`, req.UserId, symbol)
	if err != nil {
		return nil, err
	}
	if err = tx.Commit(l.ctx); err != nil {
		return nil, err
	}
	return NewListWatchlistLogic(l.ctx, l.svcCtx).ListWatchlist(&types.WatchlistReq{UserId: req.UserId})
}
