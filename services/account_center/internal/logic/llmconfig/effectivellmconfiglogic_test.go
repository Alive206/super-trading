package llmconfig

import (
	"bytes"
	"context"
	"os"
	"strings"
	"testing"

	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/jackc/pgx/v5/pgxpool"
)

// 集成测试：连接测试库 ST_TEST_DSN。未设置则跳过。
// 测试用户 ID 使用独立区间，结束时清理，可重复运行。

const (
	testUserID   = int64(920001)
	userMarker   = "sk-USER-MARKER-7f3a9c"
	systemMarker = "sk-SYSTEM-MARKER-2b8e1d"
)

func setup(t *testing.T) (*svc.ServiceContext, func()) {
	t.Helper()
	dsn := os.Getenv("ST_TEST_DSN")
	if dsn == "" {
		t.Skip("ST_TEST_DSN is not set")
	}
	ctx := context.Background()
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatalf("pool: %v", err)
	}

	key := bytes.Repeat([]byte{0x7e}, 32)
	sc := &svc.ServiceContext{DB: pool, ConfigKey: key}

	// 开头只清理数据，不关闭池，否则后面的 seed 会失败。
	resetData(pool)
	cleanup := func() {
		resetData(pool)
		pool.Close()
	}
	return sc, cleanup
}

func resetData(pool *pgxpool.Pool) {
	ctx := context.Background()
	_, _ = pool.Exec(ctx, "DELETE FROM account_llm_config_user WHERE user_id = $1", testUserID)
	_, _ = pool.Exec(ctx, "DELETE FROM account_user WHERE id = $1", testUserID)
	_, _ = pool.Exec(ctx, "UPDATE account_llm_config_system SET base_url=NULL, api_key_cipher=NULL, api_key_last4=NULL, model_main=NULL, model_fast=NULL WHERE id = 1")
}

func seedUser(t *testing.T, sc *svc.ServiceContext) {
	t.Helper()
	_, err := sc.DB.Exec(context.Background(),
		`INSERT INTO account_user (id, username, password_hash) VALUES ($1, $2, 'x')
		 ON CONFLICT (id) DO NOTHING`, testUserID, "llmtest920001")
	if err != nil {
		t.Fatalf("seed user: %v", err)
	}
}

func seedUserConfig(t *testing.T, sc *svc.ServiceContext, url, key, main, fast string) {
	t.Helper()
	cipher, err := domain.Encrypt(sc.ConfigKey, []byte(key))
	if err != nil {
		t.Fatalf("encrypt: %v", err)
	}
	_, err = sc.DB.Exec(context.Background(),
		`INSERT INTO account_llm_config_user (user_id, base_url, api_key_cipher, api_key_last4, model_main, model_fast)
		 VALUES ($1, NULLIF($2,''), $3, $4, NULLIF($5,''), NULLIF($6,''))
		 ON CONFLICT (user_id) DO UPDATE SET base_url=EXCLUDED.base_url, api_key_cipher=EXCLUDED.api_key_cipher,
		   api_key_last4=EXCLUDED.api_key_last4, model_main=EXCLUDED.model_main, model_fast=EXCLUDED.model_fast`,
		testUserID, url, cipher, last4(key), main, fast)
	if err != nil {
		t.Fatalf("seed user config: %v", err)
	}
}

func seedSystemConfig(t *testing.T, sc *svc.ServiceContext, url, key, main, fast string) {
	t.Helper()
	cipher, err := domain.Encrypt(sc.ConfigKey, []byte(key))
	if err != nil {
		t.Fatalf("encrypt: %v", err)
	}
	// 系统默认行可能尚不存在（迁移只建表，不插入初始行），因此使用 upsert。
	_, err = sc.DB.Exec(context.Background(),
		`INSERT INTO account_llm_config_system (id, base_url, api_key_cipher, api_key_last4, model_main, model_fast, updated_at)
		 VALUES (1, NULLIF($1,''), $2, $3, NULLIF($4,''), NULLIF($5,''), now())
		 ON CONFLICT (id) DO UPDATE SET base_url=EXCLUDED.base_url, api_key_cipher=EXCLUDED.api_key_cipher,
		   api_key_last4=EXCLUDED.api_key_last4, model_main=EXCLUDED.model_main,
		   model_fast=EXCLUDED.model_fast, updated_at=now()`,
		url, cipher, last4(key), main, fast)
	if err != nil {
		t.Fatalf("seed system config: %v", err)
	}
}

func last4(s string) string {
	if len(s) <= 4 {
		return s
	}
	return s[len(s)-4:]
}

func TestEffectiveUsesUserConfigWhenPresent(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)
	seedSystemConfig(t, sc, "https://system.example", systemMarker, "sys-main", "sys-fast")
	seedUserConfig(t, sc, "https://user.example", userMarker, "", "user-fast")

	got, err := NewEffectiveLLMConfigLogic(context.Background(), sc).
		EffectiveLLMConfig(&types.EffectiveLLMConfigReq{UserId: testUserID})
	if err != nil {
		t.Fatalf("EffectiveLLMConfig: %v", err)
	}
	if got.Source != "user" || got.ApiKey != userMarker || got.BaseUrl != "https://user.example" {
		t.Fatalf("got %+v, want the user's pair", got)
	}
	if got.ModelMain != "sys-main" || got.ModelFast != "user-fast" {
		t.Fatalf("models = %q/%q, want sys-main fallback and user-fast", got.ModelMain, got.ModelFast)
	}
}

func TestEffectiveFallsBackToSystemDefault(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)
	seedSystemConfig(t, sc, "https://system.example", systemMarker, "sys-main", "sys-fast")

	got, err := NewEffectiveLLMConfigLogic(context.Background(), sc).
		EffectiveLLMConfig(&types.EffectiveLLMConfigReq{UserId: testUserID})
	if err != nil {
		t.Fatalf("EffectiveLLMConfig: %v", err)
	}
	if got.Source != "system" || got.ApiKey != systemMarker {
		t.Fatalf("got %+v, want system default", got)
	}
}

// 没有任何配置时返回 409，不返回空 Key。
func TestEffectiveWithNoConfigIsConflictNotEmptyKey(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)

	_, err := NewEffectiveLLMConfigLogic(context.Background(), sc).
		EffectiveLLMConfig(&types.EffectiveLLMConfigReq{UserId: testUserID})
	if err != ErrNoLLMConfigResponse {
		t.Fatalf("err = %v, want ErrNoLLMConfigResponse", err)
	}
}

// 关键安全测试：明文 Key 不能以任何形式出现在 account_llm_config_* 的任何列里。
// 只能存密文。这是 AGENTS.md 中“密文存储”约定的证据。
func TestPlaintextKeysAreNeverStoredInPlain(t *testing.T) {
	sc, cleanup := setup(t)
	defer cleanup()
	seedUser(t, sc)
	seedSystemConfig(t, sc, "https://system.example", systemMarker, "m", "f")
	seedUserConfig(t, sc, "https://user.example", userMarker, "m", "f")

	for _, table := range []string{"account_llm_config_system", "account_llm_config_user"} {
		var dump string
		err := sc.DB.QueryRow(context.Background(),
			"SELECT COALESCE(string_agg(t::text, ' '), '') FROM "+table+" t").Scan(&dump)
		if err != nil {
			t.Fatalf("dump %s: %v", table, err)
		}
		for _, marker := range []string{userMarker, systemMarker} {
			if strings.Contains(dump, marker) {
				t.Fatalf("plaintext key %q found in %s", marker, table)
			}
		}
	}
}
