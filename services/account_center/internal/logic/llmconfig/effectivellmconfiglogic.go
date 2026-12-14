package llmconfig

import (
	"context"
	"errors"
	"net/http"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5"
	"github.com/zeromicro/go-zero/core/logx"
)

// ErrNoLLMConfigResponse 把领域错误转为 HTTP 错误。它是用户可自行处理的情况，返回 4xx。
var ErrNoLLMConfigResponse = response.NewCodeError(http.StatusConflict, response.CodeConflict, domain.ErrNoLLMConfig.Error())

// ErrConfigUnreadable 表示密文无法解密：密钥错误或数据损坏。这是服务端问题，返回 500，不伪装成“未配置”。
var ErrConfigUnreadable = response.NewCodeError(http.StatusInternalServerError, response.CodeInternal, "模型配置无法读取，请联系管理员")

type EffectiveLLMConfigLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewEffectiveLLMConfigLogic(ctx context.Context, svcCtx *svc.ServiceContext) *EffectiveLLMConfigLogic {
	return &EffectiveLLMConfigLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// EffectiveLLMConfig 返回用户生效的模型配置，明文 Key 仅供内网 agent 使用。
// 响应不写入日志，handler 不缓存，gateway 不转发此接口。
func (l *EffectiveLLMConfigLogic) EffectiveLLMConfig(req *types.EffectiveLLMConfigReq) (*types.EffectiveLLMConfigResp, error) {
	user, err := l.loadRow(`SELECT base_url, api_key_cipher, model_main, model_fast, api_protocol
		FROM account_llm_config_user WHERE user_id = $1`, req.UserId)
	if err != nil {
		return nil, err
	}
	system, err := l.loadRow(`SELECT base_url, api_key_cipher, model_main, model_fast, 'openai-responses'
		FROM account_llm_config_system WHERE id = 1`)
	if err != nil {
		return nil, err
	}

	eff, err := domain.MergeEffective(user, system)
	if errors.Is(err, domain.ErrNoLLMConfig) {
		return nil, ErrNoLLMConfigResponse
	}
	if err != nil {
		return nil, err
	}

	return &types.EffectiveLLMConfigResp{
		BaseUrl:     eff.BaseURL,
		ApiKey:      eff.APIKey,
		ApiProtocol: protocol(eff.APIProtocol),
		ModelMain:   eff.ModelMain,
		ModelFast:   eff.ModelFast,
		Source:      string(eff.Source),
	}, nil
}

// loadRow 读取一行配置并解密 Key。没有行时返回 nil，不是错误。
func (l *EffectiveLLMConfigLogic) loadRow(query string, args ...any) (*domain.LLMConfigRow, error) {
	var (
		baseURL, modelMain, modelFast, apiProtocol *string
		cipher                                     []byte
	)
	err := l.svcCtx.DB.QueryRow(l.ctx, query, args...).Scan(&baseURL, &cipher, &modelMain, &modelFast, &apiProtocol)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}

	row := &domain.LLMConfigRow{
		BaseURL:     deref(baseURL),
		APIProtocol: protocol(deref(apiProtocol)),
		ModelMain:   deref(modelMain),
		ModelFast:   deref(modelFast),
	}
	if len(cipher) > 0 {
		plain, err := domain.Decrypt(l.svcCtx.ConfigKey, cipher)
		if err != nil {
			l.Errorf("decrypt llm config: %v", err)
			return nil, ErrConfigUnreadable
		}
		row.APIKey = plain
	}
	return row, nil
}

func deref(s *string) string {
	if s == nil {
		return ""
	}
	return *s
}
