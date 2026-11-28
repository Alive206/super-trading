package response

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/zeromicro/go-zero/core/logx"
)

const (
	CodeOK           = 0
	CodeBadRequest   = 40000
	CodeUnauthorized = 40100
	CodeNotFound     = 40400
	CodeConflict     = 40900
	CodeInternal     = 50000
)

type Envelope struct {
	Code int    `json:"code"`
	Msg  string `json:"msg"`
	Data any    `json:"data"`
}

type CodeError struct {
	HTTPStatus int
	Code       int
	Msg        string
}

func (e *CodeError) Error() string { return e.Msg }

func NewCodeError(httpStatus, code int, msg string) *CodeError {
	return &CodeError{HTTPStatus: httpStatus, Code: code, Msg: msg}
}

func OK(data any) *Envelope {
	return &Envelope{Code: CodeOK, Msg: "ok", Data: data}
}

// Fail maps err to an HTTP status and envelope. JSON syntax and type errors from request
// parsing become 400. Unknown errors are logged and returned as a generic 500.
func Fail(ctx context.Context, err error) (int, *Envelope) {
	var ce *CodeError
	if errors.As(err, &ce) {
		return ce.HTTPStatus, &Envelope{Code: ce.Code, Msg: ce.Msg, Data: nil}
	}
	var syntaxErr *json.SyntaxError
	var typeErr *json.UnmarshalTypeError
	if errors.As(err, &syntaxErr) || errors.As(err, &typeErr) {
		return http.StatusBadRequest, &Envelope{Code: CodeBadRequest, Msg: "请求体格式错误", Data: nil}
	}
	if isMissingField(err) {
		return http.StatusBadRequest, &Envelope{Code: CodeBadRequest, Msg: missingFieldMsg, Data: nil}
	}
	logx.WithContext(ctx).Errorf("internal error: %v", err)
	return http.StatusInternalServerError, &Envelope{Code: CodeInternal, Msg: "服务内部错误", Data: nil}
}

// missingFieldMsg 是缺少必填字段时返回给客户端的提示。字段名不回显，避免暴露内部结构。
const missingFieldMsg = "缺少必填参数"

// isMissingField 识别 go-zero 的必填字段错误。它只是 fmt.Errorf 生成的普通错误，没有类型，
// 所以按固定的消息格式匹配，并要求同时带有 "is not set"，避免误伤其他服务端错误。
func isMissingField(err error) bool {
	msg := err.Error()
	return strings.HasPrefix(msg, "field \"") && strings.HasSuffix(msg, "\" is not set")
}
