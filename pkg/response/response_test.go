package response

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"testing"
)

// go-zero reports a missing required request field with a plain fmt error. It is a client mistake and
// must map to 400, not 500. Before the fix it fell through to the internal-error branch.
func TestFailMapsMissingRequiredFieldToBadRequest(t *testing.T) {
	err := fmt.Errorf("field %q is not set", "baseUrl")
	status, env := Fail(context.Background(), err)
	if status != http.StatusBadRequest {
		t.Fatalf("status = %d, want 400 for a missing required field", status)
	}
	if env.Code != CodeBadRequest {
		t.Fatalf("code = %d, want %d", env.Code, CodeBadRequest)
	}
}

// A genuine server failure must still be reported as 500 and must not leak its message.
func TestFailKeepsServerErrorsAsInternal(t *testing.T) {
	status, env := Fail(context.Background(), errors.New("connection refused to 10.0.0.5"))
	if status != http.StatusInternalServerError {
		t.Fatalf("status = %d, want 500", status)
	}
	if env.Msg != "服务内部错误" {
		t.Fatalf("msg = %q, want the generic message", env.Msg)
	}
}

// CodeError keeps its own status, so existing business errors are unchanged.
func TestFailKeepsCodeErrorStatus(t *testing.T) {
	status, _ := Fail(context.Background(), NewCodeError(http.StatusConflict, CodeConflict, "冲突"))
	if status != http.StatusConflict {
		t.Fatalf("status = %d, want 409", status)
	}
}
