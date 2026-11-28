package domain

import (
	"errors"
	"strings"
)

// MinAPIKeyLength 是允许保存的最短 Key 长度。过短的值多半是误填，拒绝保存，避免覆盖已有的有效配置。
const MinAPIKeyLength = 8

var ErrInvalidAPIKey = errors.New("API Key 不能为空，且长度至少为 8 个字符")

// NormalizeAPIKey 去掉首尾空白并校验长度。返回的字符串用于加密，不用于日志。
func NormalizeAPIKey(raw string) (string, error) {
	key := strings.TrimSpace(raw)
	if len(key) < MinAPIKeyLength {
		return "", ErrInvalidAPIKey
	}
	return key, nil
}

// Last4 返回 Key 的末 4 个字符，用于界面展示。Key 不足 4 个字符时返回空串，避免泄露全部内容。
func Last4(key string) string {
	if len(key) < 8 {
		return ""
	}
	return key[len(key)-4:]
}
