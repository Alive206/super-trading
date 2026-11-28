// Package domain holds hand-written domain rules for the user service.
package domain

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
)

// 密文布局：12 字节 nonce ‖ 密文 ‖ 16 字节 GCM 认证标签。与 AGENTS.md 中的约定一致。
const (
	nonceSize = 12
	tagSize   = 16
	keySize   = 32
)

var (
	ErrConfigSecretMissing = errors.New("ST_CONFIG_SECRET 未设置")
	ErrConfigSecretLength  = errors.New("ST_CONFIG_SECRET 必须是 32 字节随机值的 base64 编码")
	ErrCipherTooShort      = errors.New("密文长度不足")
	ErrDecryptFailed       = errors.New("解密失败：密钥错误或密文被篡改")
)

// ParseConfigSecret 解析 base64 编码的 32 字节主密钥。缺失或长度不对时返回错误，调用方应拒绝启动。
func ParseConfigSecret(encoded string) ([]byte, error) {
	if encoded == "" {
		return nil, ErrConfigSecretMissing
	}
	key, err := base64.StdEncoding.DecodeString(encoded)
	if err != nil || len(key) != keySize {
		return nil, ErrConfigSecretLength
	}
	return key, nil
}

// Encrypt 用 AES-256-GCM 加密明文。每次调用使用新的随机 nonce。
func Encrypt(key []byte, plaintext []byte) ([]byte, error) {
	gcm, err := newGCM(key)
	if err != nil {
		return nil, err
	}
	nonce := make([]byte, nonceSize)
	if _, err := io.ReadFull(rand.Reader, nonce); err != nil {
		return nil, fmt.Errorf("生成 nonce: %w", err)
	}
	// Seal 把密文与认证标签追加到 nonce 之后。
	return gcm.Seal(nonce, nonce, plaintext, nil), nil
}

// Decrypt 解密 Encrypt 的输出。认证失败时返回 ErrDecryptFailed，不返回任何部分明文。
func Decrypt(key []byte, sealed []byte) ([]byte, error) {
	if len(sealed) < nonceSize+tagSize {
		return nil, ErrCipherTooShort
	}
	gcm, err := newGCM(key)
	if err != nil {
		return nil, err
	}
	nonce, body := sealed[:nonceSize], sealed[nonceSize:]
	plaintext, err := gcm.Open(nil, nonce, body, nil)
	if err != nil {
		return nil, ErrDecryptFailed
	}
	return plaintext, nil
}

func newGCM(key []byte) (cipher.AEAD, error) {
	if len(key) != keySize {
		return nil, ErrConfigSecretLength
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, fmt.Errorf("创建 AES 分组: %w", err)
	}
	return cipher.NewGCM(block)
}
