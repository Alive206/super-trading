package llmconfig

import (
	"context"
	"encoding/json"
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
		baseURL, last4, modelMain, modelFast, displayName, apiProtocol *string
		catalog                                                        []byte
		updatedAt                                                      *time.Time
	)
	err := l.svcCtx.DB.QueryRow(l.ctx,
		`SELECT base_url, api_key_last4, model_main, model_fast, display_name, model_catalog, api_protocol, updated_at
		   FROM account_llm_config_user WHERE user_id = $1`, req.UserId,
	).Scan(&baseURL, &last4, &modelMain, &modelFast, &displayName, &catalog, &apiProtocol, &updatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return &types.GetUserLLMConfigResp{DisplayName: "自定义", ApiProtocol: "openai-responses", Models: []types.ModelCatalogEntry{}}, nil
	}
	if err != nil {
		return nil, err
	}

	resp := &types.GetUserLLMConfigResp{
		HasKey:      last4 != nil && *last4 != "",
		DisplayName: deref(displayName),
		ApiProtocol: protocol(deref(apiProtocol)),
		BaseUrl:     deref(baseURL),
		ApiKeyLast4: deref(last4),
		ModelMain:   deref(modelMain),
		ModelFast:   deref(modelFast),
		Models:      []types.ModelCatalogEntry{},
	}
	if len(catalog) > 0 {
		if err := json.Unmarshal(catalog, &resp.Models); err != nil {
			return nil, err
		}
	}
	if updatedAt != nil {
		resp.UpdatedAt = updatedAt.UTC().Format(time.RFC3339)
	}
	return resp, nil
}
