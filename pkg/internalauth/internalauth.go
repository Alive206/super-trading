// Package internalauth 校验 traefik 注入的共享密钥头。
//
// traefik 在转发前删除客户端传入的身份头，并写入 X-Internal-Secret。
// 下游服务只接受携带正确密钥的请求，直连下游时即使伪造身份头也会被拒绝。
package internalauth

import (
	"crypto/subtle"
	"net/http"

	"super-trading/pkg/response"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// HeaderSecret 是 traefik 与下游服务共享密钥所用的请求头。
const HeaderSecret = "X-Internal-Secret"

// Middleware 要求请求携带与 secret 相同的 X-Internal-Secret。不匹配时返回 401。
// 比较使用常量时间函数，避免通过响应时间逐字节猜测密钥。
// secret 为空时拒绝所有请求，防止配置缺失时意外放行。
func Middleware(secret string) func(http.HandlerFunc) http.HandlerFunc {
	want := []byte(secret)
	return func(next http.HandlerFunc) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			got := []byte(r.Header.Get(HeaderSecret))
			if len(want) == 0 || subtle.ConstantTimeCompare(got, want) != 1 {
				httpx.ErrorCtx(r.Context(), w,
					response.NewCodeError(http.StatusUnauthorized, response.CodeUnauthorized, "未授权的内部请求"))
				return
			}
			next(w, r)
		}
	}
}
