package domain

import (
	"errors"
	"testing"
)

func TestNormalizeAPIKeyTrimsAndRejectsShort(t *testing.T) {
	got, err := NormalizeAPIKey("  sk-abcdef12  ")
	if err != nil || got != "sk-abcdef12" {
		t.Fatalf("got %q, %v; want trimmed key", got, err)
	}
	for _, bad := range []string{"", "   ", "sk-1234"} {
		if _, err := NormalizeAPIKey(bad); !errors.Is(err, ErrInvalidAPIKey) {
			t.Fatalf("%q: err = %v, want ErrInvalidAPIKey", bad, err)
		}
	}
}

func TestLast4ShowsOnlyTheTail(t *testing.T) {
	if got := Last4("sk-abcdef1234"); got != "1234" {
		t.Fatalf("Last4 = %q, want 1234", got)
	}
}

// A key shorter than the display threshold must not be shown at all, even partially.
func TestLast4HidesShortKeys(t *testing.T) {
	if got := Last4("abcdefg"); got != "" {
		t.Fatalf("Last4 of a 7-char key = %q, want empty", got)
	}
}
