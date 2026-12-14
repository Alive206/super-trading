package llmconfig

import (
	"context"
	"errors"
	"strconv"
	"strings"
	"testing"

	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

const writeMarker = "sk-WRITE-MARKER-4f1a9c"

// 写入只允许本人。写入后密文能解回原文，数据库中不出现明文，响应不回显 Key。
func TestSetUserConfigStoresEncryptedKeyAndLast4Only(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	resp, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId:    testUserID,
		BaseUrl:   "https://api.example.com/v1",
		ApiKey:    writeMarker,
		ModelMain: "m-main",
		ModelFast: "m-fast",
	})
	if err != nil {
		t.Fatalf("SetUserLLMConfig: %v", err)
	}

	if strings.Contains(respText(t, resp), writeMarker) {
		t.Fatal("response echoed the API key")
	}
	// The marker ends in "1a9c", so the stored last-four value must be exactly that.
	if resp.ApiKeyLast4 != "1a9c" {
		t.Fatalf("last4 = %q, want 1a9c", resp.ApiKeyLast4)
	}

	// Check the bytes, not the text form: a bytea column renders as a hex escape in row text, so a text
	// search cannot see a plaintext stored there. position() on the bytea finds the raw bytes.
	var leaked bool
	if err := sc.DB.QueryRow(context.Background(),
		"SELECT position($1::bytea in api_key_cipher) > 0 FROM account_llm_config_user WHERE user_id = $2",
		[]byte(writeMarker), testUserID).Scan(&leaked); err != nil {
		t.Fatalf("byte check: %v", err)
	}
	if leaked {
		t.Fatal("plaintext key bytes found in api_key_cipher")
	}
}

// 写入的密文必须能被生效配置接口解回，证明加解密两端使用同一密钥与布局。
func TestSavedKeyRoundTripsThroughEffectiveConfig(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	_, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId:  testUserID,
		BaseUrl: "https://api.example.com/v1",
		ApiKey:  writeMarker,
	})
	if err != nil {
		t.Fatalf("SetUserLLMConfig: %v", err)
	}

	got, err := NewEffectiveLLMConfigLogic(context.Background(), sc).
		EffectiveLLMConfig(&types.EffectiveLLMConfigReq{UserId: testUserID})
	if err != nil {
		t.Fatalf("EffectiveLLMConfig: %v", err)
	}
	if got.ApiKey != writeMarker || got.Source != "user" {
		t.Fatalf("effective = %+v, want the saved key with source user", got)
	}
}

// 空 Key 与过短 Key 都拒绝，不能把空值写进库里覆盖已有配置。
func TestSetUserConfigRejectsBlankAndShortKeys(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	for name, key := range map[string]string{"blank": "", "spaces": "   ", "short": "abc"} {
		t.Run(name, func(t *testing.T) {
			_, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
				UserId:  testUserID,
				BaseUrl: "https://api.example.com/v1",
				ApiKey:  key,
			})
			if !errors.Is(err, ErrInvalidKey) {
				t.Fatalf("err = %v, want ErrInvalidKey", err)
			}
		})
	}
}

// 写入不能为未知用户建立配置，否则密文会挂在一个不存在的账号下。
func TestSetUserConfigRejectsUnknownUser(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()

	_, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId:  testUserID + 999,
		BaseUrl: "https://api.example.com/v1",
		ApiKey:  writeMarker,
	})
	if !errors.Is(err, ErrUserNotFound) {
		t.Fatalf("err = %v, want ErrUserNotFound", err)
	}
}

// 用户 A 的写入不能改动用户 B 的配置。
func TestSetUserConfigDoesNotTouchOtherUsers(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)
	seedOtherUserConfig(t, sc, testUserID+1, "https://other.example.com")

	_, err := NewSetUserLLMConfigLogic(context.Background(), sc).SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId:  testUserID,
		BaseUrl: "https://mine.example.com/v1",
		ApiKey:  writeMarker,
	})
	if err != nil {
		t.Fatalf("SetUserLLMConfig: %v", err)
	}

	var otherURL string
	if err := sc.DB.QueryRow(context.Background(),
		"SELECT base_url FROM account_llm_config_user WHERE user_id = $1", testUserID+1).Scan(&otherURL); err != nil {
		t.Fatalf("read other user: %v", err)
	}
	if otherURL != "https://other.example.com" {
		t.Fatalf("other user's base_url changed to %q", otherURL)
	}
}

// seedOtherUserConfig inserts a config row for a second user, with its own key, so the isolation test has
// a real neighbour to check.
func seedOtherUserConfig(t *testing.T, sc *svc.ServiceContext, userID int64, url string) {
	t.Helper()
	if _, err := sc.DB.Exec(context.Background(),
		`INSERT INTO account_user (id, username, password_hash) VALUES ($1, $2, 'x') ON CONFLICT (id) DO NOTHING`,
		userID, "llmother"+strconv.FormatInt(userID, 10)); err != nil {
		t.Fatalf("seed other user: %v", err)
	}
	cipher, err := domain.Encrypt(sc.ConfigKey, []byte("sk-OTHER-USER-KEY-0000"))
	if err != nil {
		t.Fatalf("encrypt: %v", err)
	}
	if _, err := sc.DB.Exec(context.Background(),
		`INSERT INTO account_llm_config_user (user_id, base_url, api_key_cipher, api_key_last4) VALUES ($1, $2, $3, '0000')
		 ON CONFLICT (user_id) DO UPDATE SET base_url = EXCLUDED.base_url, api_key_cipher = EXCLUDED.api_key_cipher`,
		userID, url, cipher); err != nil {
		t.Fatalf("seed other config: %v", err)
	}
	t.Cleanup(func() {
		_, _ = sc.DB.Exec(context.Background(), "DELETE FROM account_llm_config_user WHERE user_id = $1", userID)
		_, _ = sc.DB.Exec(context.Background(), "DELETE FROM account_user WHERE id = $1", userID)
	})
}

// respText renders the response fields a client would see, so the test checks what leaves the service.
func respText(t *testing.T, r *types.SetUserLLMConfigResp) string {
	t.Helper()
	return r.BaseUrl + " " + r.ApiKeyLast4 + " " + r.ModelMain + " " + r.ModelFast + " " + r.UpdatedAt
}

func TestRepeatedSaveKeepsKeyAndOverwritesCatalogAndProtocol(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)
	ctx := context.Background()
	logic := NewSetUserLLMConfigLogic(ctx, sc)
	_, err := logic.SetUserLLMConfig(&types.SetUserLLMConfigReq{
		UserId: testUserID, BaseUrl: "https://api.example.com/v1", ApiKey: writeMarker,
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, value := range []string{"openai-chat-completions", "anthropic-messages", "gemini-api", "openai-responses"} {
		resp, err := logic.SetUserLLMConfig(&types.SetUserLLMConfigReq{
			UserId: testUserID, BaseUrl: "https://api.example.com", ApiProtocol: value,
			DisplayName: "自定义", ModelMain: "chosen-model",
			Models: []types.ModelCatalogEntry{{Name: "测试模型", Model: "chosen-model"}},
		})
		if err != nil {
			t.Fatal(err)
		}
		if resp.ApiProtocol != value || resp.ApiKeyLast4 != domain.Last4(writeMarker) {
			t.Fatal("save did not preserve the key or overwrite the protocol")
		}
		got, err := NewGetUserLLMConfigLogic(ctx, sc).GetUserLLMConfig(&types.GetUserLLMConfigReq{UserId: testUserID})
		if err != nil {
			t.Fatal(err)
		}
		if got.ApiProtocol != value || len(got.Models) != 1 || got.Models[0].Model != "chosen-model" {
			t.Fatal("catalog or protocol did not round trip")
		}
		effective, err := NewEffectiveLLMConfigLogic(ctx, sc).EffectiveLLMConfig(&types.EffectiveLLMConfigReq{UserId: testUserID})
		if err != nil {
			t.Fatal(err)
		}
		if effective.ApiProtocol != value || effective.ApiKey != writeMarker {
			t.Fatal("effective config did not preserve the key or protocol")
		}
	}
}
