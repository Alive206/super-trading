package internalauth

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"

	"super-trading/pkg/response"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// init 注册与 main 相同的错误处理器，使 CodeError 映射为对应的 HTTP 状态码。
func init() {
	httpx.SetErrorHandlerCtx(func(ctx context.Context, err error) (int, any) {
		return response.Fail(ctx, err)
	})
}

func serve(secret, header string) int {
	h := Middleware(secret)(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
	})
	req := httptest.NewRequest(http.MethodGet, "/x", nil)
	if header != "" {
		req.Header.Set(HeaderSecret, header)
	}
	rec := httptest.NewRecorder()
	h(rec, req)
	return rec.Code
}

func TestMiddleware(t *testing.T) {
	cases := []struct {
		name   string
		secret string
		header string
		want   int
	}{
		{"matching secret passes", "s3cret", "s3cret", http.StatusOK},
		{"missing header is rejected", "s3cret", "", http.StatusUnauthorized},
		{"wrong secret is rejected", "s3cret", "wrong", http.StatusUnauthorized},
		{"empty configured secret rejects everything", "", "", http.StatusUnauthorized},
		{"empty configured secret rejects empty header too", "", "", http.StatusUnauthorized},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := serve(c.secret, c.header); got != c.want {
				t.Fatalf("status = %d, want %d", got, c.want)
			}
		})
	}
}
