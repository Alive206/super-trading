package llmconfig

import (
	"context"
	"errors"
	"net/http"
	"time"

	"super-trading/pkg/response"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5"
	"github.com/zeromicro/go-zero/core/logx"
)

// ErrInvalidKey 表示 Key 为空或过短。请求在访问数据库之前就被拒绝，因此不会覆盖已有配置。
var ErrInvalidKey = response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, domain.ErrInvalidAPIKey.Error())

// ErrUserNotFound 表示写入的账号不存在。不为不存在的用户建立配置。
var ErrUserNotFound = response.NewCodeError(http.StatusNotFound, response.CodeNotFound, "用户不存在")

type SetUserLLMConfigLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewSetUserLLMConfigLogic(ctx context.Context, svcCtx *svc.ServiceContext) *SetUserLLMConfigLogic {
	return &SetUserLLMConfigLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// SetUserLLMConfig 保存用户自己的模型配置。明文 Key 加密后存入，响应只返回末 4 位。
// 写入只作用于 req.UserId 对应的一行，不会影响其他用户或系统默认。
func (l *SetUserLLMConfigLogic) SetUserLLMConfig(req *types.SetUserLLMConfigReq) (*types.SetUserLLMConfigResp, error) {
	key, err := domain.NormalizeAPIKey(req.ApiKey)
	if err != nil {
		return nil, ErrInvalidKey
	}

	var exists bool
	err = l.svcCtx.DB.QueryRow(l.ctx,
		`SELECT EXISTS (SELECT 1 FROM account_user WHERE id = $1)`, req.UserId,
	).Scan(&exists)
	if err != nil {
		return nil, err
	}
	if !exists {
		return nil, ErrUserNotFound
	}

	cipher, err := domain.Encrypt(l.svcCtx.ConfigKey, []byte(key))
	if err != nil {
		l.Errorf("encrypt llm config: %v", err)
		return nil, err
	}

	now := time.Now().UTC()
	last4 := domain.Last4(key)
	_, err = l.svcCtx.DB.Exec(l.ctx,
		`INSERT INTO account_llm_config_user
		   (user_id, base_url, api_key_cipher, api_key_last4, model_main, model_fast, updated_at)
		 VALUES ($1, NULLIF($2, ''), $3, $4, NULLIF($5, ''), NULLIF($6, ''), $7)
		 ON CONFLICT (user_id) DO UPDATE SET
		   base_url       = EXCLUDED.base_url,
		   api_key_cipher = EXCLUDED.api_key_cipher,
		   api_key_last4  = EXCLUDED.api_key_last4,
		   model_main     = EXCLUDED.model_main,
		   model_fast     = EXCLUDED.model_fast,
		   updated_at     = EXCLUDED.updated_at`,
		req.UserId, req.BaseUrl, cipher, last4, req.ModelMain, req.ModelFast, now,
	)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrUserNotFound
		}
		return nil, err
	}

	return &types.SetUserLLMConfigResp{
		BaseUrl:     req.BaseUrl,
		ApiKeyLast4: last4,
		ModelMain:   req.ModelMain,
		ModelFast:   req.ModelFast,
		UpdatedAt:   now.Format(time.RFC3339),
	}, nil
}
