package watchlist

import (
	"context"
	"net/http"
	"super-trading/pkg/response"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type ReorderWatchlistLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewReorderWatchlistLogic(ctx context.Context, svcCtx *svc.ServiceContext) *ReorderWatchlistLogic {
	return &ReorderWatchlistLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *ReorderWatchlistLogic) ReorderWatchlist(req *types.ReorderWatchReq) (resp *types.WatchlistResp, err error) {
	seen := make(map[string]bool, len(req.Symbols))
	for _, symbol := range req.Symbols {
		if !symbolPattern.MatchString(symbol) || seen[symbol] {
			return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "排序包含无效或重复代码")
		}
		seen[symbol] = true
	}
	tx, err := l.svcCtx.DB.Begin(l.ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(l.ctx)
	if _, err = tx.Exec(l.ctx, `SELECT id FROM account_user WHERE id=$1 FOR UPDATE`, req.UserId); err != nil {
		return nil, err
	}
	rows, err := tx.Query(l.ctx, `SELECT symbol FROM account_watchlist WHERE user_id=$1`, req.UserId)
	if err != nil {
		return nil, err
	}
	count := 0
	valid := true
	for rows.Next() {
		var symbol string
		if err = rows.Scan(&symbol); err != nil {
			rows.Close()
			return nil, err
		}
		count++
		if !seen[symbol] {
			valid = false
		}
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return nil, err
	}
	if !valid || count != len(req.Symbols) {
		return nil, response.NewCodeError(http.StatusConflict, response.CodeConflict, "自选列表已变化，请刷新后排序")
	}
	for index, symbol := range req.Symbols {
		if _, err = tx.Exec(l.ctx, `UPDATE account_watchlist SET position=$3 WHERE user_id=$1 AND symbol=$2`, req.UserId, symbol, index+1); err != nil {
			return nil, err
		}
	}
	if err = tx.Commit(l.ctx); err != nil {
		return nil, err
	}
	return NewListWatchlistLogic(l.ctx, l.svcCtx).ListWatchlist(&types.WatchlistReq{UserId: req.UserId})
}
