package domain

import (
	"errors"
	"testing"
)

func row(url, key, main, fast string) *LLMConfigRow {
	return &LLMConfigRow{BaseURL: url, APIKey: []byte(key), ModelMain: main, ModelFast: fast}
}

// 用户有 Key：整组用用户的 URL 与 Key，模型名为空则回退系统默认。
func TestUserKeyWinsAndFallsBackOnModelNames(t *testing.T) {
	user := row("https://user.example", "user-key", "", "user-fast")
	system := row("https://system.example", "system-key", "sys-main", "sys-fast")

	got, err := MergeEffective(user, system)
	if err != nil {
		t.Fatalf("MergeEffective: %v", err)
	}
	if got.Source != SourceUser {
		t.Fatalf("source = %q, want user", got.Source)
	}
	if got.BaseURL != "https://user.example" || got.APIKey != "user-key" {
		t.Fatalf("got URL/key = %q/%q, want the user's pair", got.BaseURL, got.APIKey)
	}
	if got.ModelMain != "sys-main" {
		t.Fatalf("ModelMain = %q, want fallback sys-main", got.ModelMain)
	}
	if got.ModelFast != "user-fast" {
		t.Fatalf("ModelFast = %q, want user-fast", got.ModelFast)
	}
}

// 关键：用户有 Key 但没有 URL 时，不能回退到系统的 URL。URL 与 Key 必须同源。
func TestUserKeyDoesNotMixWithSystemURL(t *testing.T) {
	user := row("", "user-key", "", "")
	system := row("https://system.example", "system-key", "", "")

	got, err := MergeEffective(user, system)
	if err != nil {
		t.Fatalf("MergeEffective: %v", err)
	}
	if got.BaseURL != "" {
		t.Fatalf("BaseURL = %q, want empty: the user's key must not be paired with the system URL", got.BaseURL)
	}
	if got.APIKey != "user-key" {
		t.Fatalf("APIKey = %q, want user-key", got.APIKey)
	}
}

// 用户没有 Key：整组用系统的，用户设置的 URL 与模型名被忽略。
func TestSystemDefaultUsedWhenUserHasNoKey(t *testing.T) {
	user := row("https://user.example", "", "user-main", "user-fast")
	system := row("https://system.example", "system-key", "sys-main", "sys-fast")

	got, err := MergeEffective(user, system)
	if err != nil {
		t.Fatalf("MergeEffective: %v", err)
	}
	if got.Source != SourceSystem {
		t.Fatalf("source = %q, want system", got.Source)
	}
	if got.BaseURL != "https://system.example" || got.APIKey != "system-key" {
		t.Fatalf("got URL/key = %q/%q, want the system pair", got.BaseURL, got.APIKey)
	}
	if got.ModelMain != "sys-main" || got.ModelFast != "sys-fast" {
		t.Fatalf("models = %q/%q, want system defaults", got.ModelMain, got.ModelFast)
	}
}

func TestNoConfigAnywhereIsAnError(t *testing.T) {
	_, err := MergeEffective(nil, nil)
	if !errors.Is(err, ErrNoLLMConfig) {
		t.Fatalf("err = %v, want ErrNoLLMConfig", err)
	}
}

func TestRowsWithoutKeysAreAnError(t *testing.T) {
	_, err := MergeEffective(row("https://u", "", "", ""), row("https://s", "", "m", ""))
	if !errors.Is(err, ErrNoLLMConfig) {
		t.Fatalf("err = %v, want ErrNoLLMConfig", err)
	}
}

func TestSystemOnlyWhenUserRowMissing(t *testing.T) {
	system := row("https://system.example", "system-key", "sys-main", "sys-fast")
	got, err := MergeEffective(nil, system)
	if err != nil {
		t.Fatalf("MergeEffective: %v", err)
	}
	if got.Source != SourceSystem || got.APIKey != "system-key" {
		t.Fatalf("got %+v, want system source with system-key", got)
	}
}
