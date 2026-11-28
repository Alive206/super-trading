package llmconfig

import (
	"context"
	"errors"
	"time"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5"
	"github.com/zeromicro/go-zero/core/logx"
)

type GetUserLLMConfigLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewGetUserLLMConfigLogic(ctx context.Context, svcCtx *svc.ServiceContext) *GetUserLLMConfigLogic {
	return &GetUserLLMConfigLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// GetUserLLMConfig 返回调用者自己保存的配置的非敏感部分。SQL 不读取 api_key_cipher 列，
// 因此密文与明文都不会进入这条路径。没有保存过时返回空状态。
func (l *GetUserLLMConfigLogic) GetUserLLMConfig(req *types.GetUserLLMConfigReq) (*types.GetUserLLMConfigResp, error) {
	var (
		baseURL, last4, modelMain, modelFast *string
		updatedAt                            *time.Time
	)
	err := l.svcCtx.DB.QueryRow(l.ctx,
		`SELECT base_url, api_key_last4, model_main, model_fast, updated_at
		   FROM account_llm_config_user WHERE user_id = $1`, req.UserId,
	).Scan(&baseURL, &last4, &modelMain, &modelFast, &updatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return &types.GetUserLLMConfigResp{}, nil
	}
	if err != nil {
		return nil, err
	}

	resp := &types.GetUserLLMConfigResp{
		HasKey:      last4 != nil && *last4 != "",
		BaseUrl:     deref(baseURL),
		ApiKeyLast4: deref(last4),
		ModelMain:   deref(modelMain),
		ModelFast:   deref(modelFast),
	}
	if updatedAt != nil {
		resp.UpdatedAt = updatedAt.UTC().Format(time.RFC3339)
	}
	return resp, nil
}
