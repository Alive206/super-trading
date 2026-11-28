package llmconfig

import (
	"context"
	"strings"
	"testing"

	"super-trading/services/account_center/internal/types"
)

// 读取自己的配置只返回非敏感字段：是否已设置、末 4 位、地址与模型名。响应结构中没有 Key 字段。
func TestGetUserLLMConfigReturnsOnlyNonSecretFields(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	_, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId: testUserID, BaseUrl: "https://api.example.com/v1", ApiKey: writeMarker,
		ModelMain: "m-main",
	})
	if err != nil {
		t.Fatalf("write: %v", err)
	}

	got, err := NewGetUserLLMConfigLogic(context.Background(), sc).GetUserLLMConfig(&types.GetUserLLMConfigReq{UserId: testUserID})
	if err != nil {
		t.Fatalf("GetUserLLMConfig: %v", err)
	}
	if !got.HasKey {
		t.Fatal("HasKey = false after a key was saved")
	}
	if got.ApiKeyLast4 != "1a9c" {
		t.Fatalf("ApiKeyLast4 = %q, want 1a9c", got.ApiKeyLast4)
	}
	if got.BaseUrl != "https://api.example.com/v1" || got.ModelMain != "m-main" {
		t.Fatalf("got %+v, want saved URL and model", got)
	}
	if strings.Contains(got.BaseUrl+got.ApiKeyLast4+got.ModelMain+got.ModelFast, writeMarker) {
		t.Fatal("response contains the full key")
	}
}

// 没有保存过配置时返回空状态，不返回错误，让前端能显示“未设置”。
func TestGetUserLLMConfigWithNothingSavedIsEmptyNotError(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	got, err := NewGetUserLLMConfigLogic(context.Background(), sc).GetUserLLMConfig(&types.GetUserLLMConfigReq{UserId: testUserID})
	if err != nil {
		t.Fatalf("GetUserLLMConfig: %v", err)
	}
	if got.HasKey || got.ApiKeyLast4 != "" {
		t.Fatalf("got %+v, want an empty state", got)
	}
}
