package domain

import "errors"

// ErrNoLLMConfig 表示用户没有配置，系统默认也没有可用的 Key。调用方必须返回错误，不能返回空 Key。
var ErrNoLLMConfig = errors.New("未配置模型：请在设置中填写 API Key，或由管理员设置系统默认")

// LLMConfigRow 是一行配置（用户或系统）读出的原始值。空字符串表示未设置。
type LLMConfigRow struct {
	BaseURL     string
	APIKey      []byte // 已解密的明文；未设置时为空
	APIProtocol string
	ModelMain   string
	ModelFast   string
}

// Source 标明生效配置来自哪里。
type Source string

const (
	SourceUser   Source = "user"
	SourceSystem Source = "system"
)

// Effective 是合并后的生效配置。
type Effective struct {
	BaseURL     string
	APIKey      string
	APIProtocol string
	ModelMain   string
	ModelFast   string
	Source      Source
}

// MergeEffective 按整组覆盖规则合并：
//   - 用户配置有 API Key 时，整组使用用户的 BaseURL 与 Key，避免 URL 用用户的、Key 用系统的。
//   - 用户模型名为空时，回退系统默认的同名模型。
//   - 用户没有 Key 时，整组使用系统默认。
//   - 两者都没有 Key：返回 ErrNoLLMConfig。
//
// user 与 system 可以为 nil，表示该行不存在。
func MergeEffective(user, system *LLMConfigRow) (Effective, error) {
	if user != nil && len(user.APIKey) > 0 {
		eff := Effective{
			BaseURL:     user.BaseURL,
			APIKey:      string(user.APIKey),
			APIProtocol: user.APIProtocol,
			ModelMain:   user.ModelMain,
			ModelFast:   user.ModelFast,
			Source:      SourceUser,
		}
		if system != nil {
			if eff.ModelMain == "" {
				eff.ModelMain = system.ModelMain
			}
			if eff.ModelFast == "" {
				eff.ModelFast = system.ModelFast
			}
		}
		return eff, nil
	}

	if system != nil && len(system.APIKey) > 0 {
		return Effective{
			BaseURL:     system.BaseURL,
			APIKey:      string(system.APIKey),
			APIProtocol: system.APIProtocol,
			ModelMain:   system.ModelMain,
			ModelFast:   system.ModelFast,
			Source:      SourceSystem,
		}, nil
	}

	return Effective{}, ErrNoLLMConfig
}
