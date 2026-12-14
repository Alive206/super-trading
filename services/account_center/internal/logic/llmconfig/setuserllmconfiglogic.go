package llmconfig

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"strings"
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
	if len(req.Models) > 100 {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "模型目录最多保存 100 个模型")
	}
	if req.Models == nil {
		req.Models = []types.ModelCatalogEntry{}
	}
	seen := make(map[string]struct{}, len(req.Models))
	for i := range req.Models {
		req.Models[i].Name = strings.TrimSpace(req.Models[i].Name)
		req.Models[i].Model = strings.TrimSpace(req.Models[i].Model)
		if req.Models[i].Name == "" || req.Models[i].Model == "" || len(req.Models[i].Name) > 100 || len(req.Models[i].Model) > 100 {
			return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "模型名称和模型 ID 不能为空且不能超过 100 个字符")
		}
		if _, ok := seen[req.Models[i].Model]; ok {
			return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "模型 ID 不能重复")
		}
		seen[req.Models[i].Model] = struct{}{}
	}
	displayName := strings.TrimSpace(req.DisplayName)
	if displayName == "" {
		displayName = "自定义"
	}
	apiProtocol := protocol(req.ApiProtocol)
	if req.ApiProtocol != "" && strings.ToLower(strings.TrimSpace(req.ApiProtocol)) != apiProtocol {
		return nil, response.NewCodeError(http.StatusBadRequest, response.CodeBadRequest, "不支持的 API 协议")
	}
	catalog, err := json.Marshal(req.Models)
	if err != nil {
		return nil, err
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

	var cipher []byte
	var last4 string
	if strings.TrimSpace(req.ApiKey) != "" {
		key, err := domain.NormalizeAPIKey(req.ApiKey)
		if err != nil {
			return nil, ErrInvalidKey
		}
		cipher, err = domain.Encrypt(l.svcCtx.ConfigKey, []byte(key))
		if err != nil {
			l.Errorf("encrypt llm config: %v", err)
			return nil, err
		}
		last4 = domain.Last4(key)
	} else {
		err := l.svcCtx.DB.QueryRow(l.ctx,
			`SELECT api_key_cipher, api_key_last4 FROM account_llm_config_user WHERE user_id = $1`, req.UserId,
		).Scan(&cipher, &last4)
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrInvalidKey
		}
		if err != nil {
			return nil, err
		}
		if len(cipher) == 0 {
			return nil, ErrInvalidKey
		}
	}

	now := time.Now().UTC()
	_, err = l.svcCtx.DB.Exec(l.ctx,
		`INSERT INTO account_llm_config_user
		   (user_id, base_url, api_key_cipher, api_key_last4, model_main, model_fast, display_name, model_catalog, api_protocol, updated_at)
		 VALUES ($1, NULLIF($2, ''), $3, $4, NULLIF($5, ''), NULLIF($6, ''), $7, $8::jsonb, $9, $10)
		 ON CONFLICT (user_id) DO UPDATE SET
		   base_url       = EXCLUDED.base_url,
		   api_key_cipher = EXCLUDED.api_key_cipher,
		   api_key_last4  = EXCLUDED.api_key_last4,
		   model_main     = EXCLUDED.model_main,
		   model_fast     = EXCLUDED.model_fast,
		   display_name   = EXCLUDED.display_name,
		   model_catalog  = EXCLUDED.model_catalog,
		   api_protocol   = EXCLUDED.api_protocol,
		   updated_at     = EXCLUDED.updated_at`,
		req.UserId, req.BaseUrl, cipher, last4, req.ModelMain, req.ModelFast, displayName, string(catalog), apiProtocol, now,
	)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrUserNotFound
		}
		return nil, err
	}

	return &types.SetUserLLMConfigResp{
		DisplayName: displayName,
		BaseUrl:     req.BaseUrl,
		ApiKeyLast4: last4,
		ApiProtocol: apiProtocol,
		ModelMain:   req.ModelMain,
		ModelFast:   req.ModelFast,
		Models:      req.Models,
		UpdatedAt:   now.Format(time.RFC3339),
	}, nil
}

func protocol(value string) string {
	switch strings.ToLower(strings.TrimSpace(value)) {
	case "openai-chat-completions":
		return "openai-chat-completions"
	case "anthropic-messages":
		return "anthropic-messages"
	case "gemini-api":
		return "gemini-api"
	default:
		return "openai-responses"
	}
}
