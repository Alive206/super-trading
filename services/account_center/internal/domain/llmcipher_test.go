package domain

import (
	"bytes"
	"encoding/base64"
	"errors"
	"testing"
)

func testKey(t *testing.T) []byte {
	t.Helper()
	key := bytes.Repeat([]byte{0x42}, keySize)
	return key
}

func TestEncryptDecryptRoundTrip(t *testing.T) {
	key := testKey(t)
	plain := []byte("sk-test-1234567890")

	sealed, err := Encrypt(key, plain)
	if err != nil {
		t.Fatalf("Encrypt: %v", err)
	}
	got, err := Decrypt(key, sealed)
	if err != nil {
		t.Fatalf("Decrypt: %v", err)
	}
	if !bytes.Equal(got, plain) {
		t.Fatalf("round trip = %q, want %q", got, plain)
	}
}

// 密文中不能出现明文，否则加密无效。
func TestCiphertextDoesNotContainPlaintext(t *testing.T) {
	key := testKey(t)
	plain := []byte("sk-SECRET-MARKER-987")

	sealed, err := Encrypt(key, plain)
	if err != nil {
		t.Fatalf("Encrypt: %v", err)
	}
	if bytes.Contains(sealed, plain) {
		t.Fatal("ciphertext contains plaintext")
	}
}

// 每次加密使用新 nonce，因此相同明文的密文不同。
func TestNonceIsFreshPerEncryption(t *testing.T) {
	key := testKey(t)
	a, _ := Encrypt(key, []byte("same"))
	b, _ := Encrypt(key, []byte("same"))
	if bytes.Equal(a, b) {
		t.Fatal("two encryptions of the same plaintext are identical: nonce is reused")
	}
	if bytes.Equal(a[:nonceSize], b[:nonceSize]) {
		t.Fatal("nonce prefix must differ between encryptions")
	}
}

func TestDecryptRejectsTamperedCiphertext(t *testing.T) {
	key := testKey(t)
	sealed, _ := Encrypt(key, []byte("payload"))
	sealed[len(sealed)-1] ^= 0x01 // 翻转认证标签的一位

	got, err := Decrypt(key, sealed)
	if !errors.Is(err, ErrDecryptFailed) {
		t.Fatalf("tampered ciphertext: err = %v, want ErrDecryptFailed", err)
	}
	if got != nil {
		t.Fatal("tampered ciphertext returned partial plaintext")
	}
}

func TestDecryptRejectsWrongKey(t *testing.T) {
	sealed, _ := Encrypt(testKey(t), []byte("payload"))
	other := bytes.Repeat([]byte{0x99}, keySize)

	if _, err := Decrypt(other, sealed); !errors.Is(err, ErrDecryptFailed) {
		t.Fatalf("wrong key: err = %v, want ErrDecryptFailed", err)
	}
}

func TestDecryptRejectsShortCiphertext(t *testing.T) {
	if _, err := Decrypt(testKey(t), []byte("short")); !errors.Is(err, ErrCipherTooShort) {
		t.Fatalf("err = %v, want ErrCipherTooShort", err)
	}
}

func TestParseConfigSecret(t *testing.T) {
	valid := base64.StdEncoding.EncodeToString(bytes.Repeat([]byte{0x01}, keySize))

	if _, err := ParseConfigSecret(valid); err != nil {
		t.Fatalf("valid 32-byte key rejected: %v", err)
	}
	if _, err := ParseConfigSecret(""); !errors.Is(err, ErrConfigSecretMissing) {
		t.Fatalf("empty: err = %v, want ErrConfigSecretMissing", err)
	}
	short := base64.StdEncoding.EncodeToString([]byte("too-short"))
	if _, err := ParseConfigSecret(short); !errors.Is(err, ErrConfigSecretLength) {
		t.Fatalf("short key: err = %v, want ErrConfigSecretLength", err)
	}
	if _, err := ParseConfigSecret("not base64!!"); !errors.Is(err, ErrConfigSecretLength) {
		t.Fatalf("non-base64: err = %v, want ErrConfigSecretLength", err)
	}
}
