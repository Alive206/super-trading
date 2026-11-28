package auth

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"sort"
	"strings"
	"time"

	"super-trading/pkg/internalauth"
	"super-trading/pkg/response"
	"super-trading/services/iam/internal/svc"
	"super-trading/services/iam/internal/types"

	"github.com/golang-jwt/jwt/v4"
	"github.com/zeromicro/go-zero/core/logx"
)

// ErrUnauthorized 表示 token 缺失、无效或已过期。ForwardAuth 据此返回 401。
var ErrUnauthorized = response.NewCodeError(http.StatusUnauthorized, response.CodeUnauthorized, "未登录或登录已过期")

// Identity 是 verify 通过后返回给 traefik 的身份，会被写入转发请求的头。
type Identity struct {
	UserID   int64
	Username string
	Roles    []string
}

type VerifyLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewVerifyLogic(ctx context.Context, svcCtx *svc.ServiceContext) *VerifyLogic {
	return &VerifyLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

// Verify 校验 Bearer JWT，查询用户名与角色。
// 用户名从 account_center 服务取，角色从 iam_user_role 取。两者都只读。
func (l *VerifyLogic) Verify(req *types.VerifyReq) (*types.VerifyResp, error) {
	ident, err := l.identify(req.Authorization)
	if err != nil {
		return nil, err
	}
	return &types.VerifyResp{UserId: ident.UserID, Username: ident.Username, Roles: ident.Roles}, nil
}

// identify 是 Verify 与 ForwardAuth 共用的核心逻辑。
func (l *VerifyLogic) identify(authorization string) (*Identity, error) {
	raw, ok := strings.CutPrefix(authorization, "Bearer ")
	if !ok || raw == "" {
		return nil, ErrUnauthorized
	}

	claims := jwt.MapClaims{}
	_, err := jwt.ParseWithClaims(raw, claims,
		func(*jwt.Token) (any, error) { return []byte(l.svcCtx.Config.Auth.AccessSecret), nil },
		jwt.WithValidMethods([]string{jwt.SigningMethodHS256.Alg()}),
		jwt.WithJSONNumber(),
	)
	if err != nil {
		return nil, ErrUnauthorized
	}
	sub, ok := claims["sub"].(json.Number)
	if !ok {
		return nil, ErrUnauthorized
	}
	userID, err := sub.Int64()
	if err != nil || userID <= 0 {
		return nil, ErrUnauthorized
	}

	username, err := usernameOf(l.ctx, l.svcCtx, userID)
	if err != nil {
		return nil, err
	}
	roles, err := l.rolesOf(userID)
	if err != nil {
		return nil, err
	}
	return &Identity{UserID: userID, Username: username, Roles: roles}, nil
}

// usernameOf 向 user 查询用户名。用户已删除时返回 ErrUnauthorized，使该 token 失效。
func usernameOf(ctx context.Context, svcCtx *svc.ServiceContext, userID int64) (string, error) {
	addr, ok := svcCtx.AccountCenter.Next()
	if !ok {
		return "", response.NewCodeError(http.StatusServiceUnavailable, response.CodeInternal, "用户服务不可用")
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet,
		fmt.Sprintf("http://%s/internal/account/users/%d", addr, userID), nil)
	if err != nil {
		return "", err
	}
	req.Header.Set(internalauth.HeaderSecret, svcCtx.Config.InternalSecret)

	client := &http.Client{Timeout: 5 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return "", response.NewCodeError(http.StatusServiceUnavailable, response.CodeInternal, "用户服务不可用")
	}
	defer resp.Body.Close()

	if resp.StatusCode == http.StatusNotFound {
		return "", ErrUnauthorized
	}
	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("iam: account_center get status %d", resp.StatusCode)
	}

	raw, err := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
	if err != nil {
		return "", err
	}
	var env struct {
		Code int `json:"code"`
		Data struct {
			Username string `json:"username"`
		} `json:"data"`
	}
	if err := json.Unmarshal(raw, &env); err != nil {
		return "", fmt.Errorf("iam: decode account_center get: %w", err)
	}
	if env.Code != response.CodeOK {
		return "", ErrUnauthorized
	}
	return env.Data.Username, nil
}

// rolesOf 从 iam_user_role 读取角色编码，按字典序排序，保证输出稳定。
func (l *VerifyLogic) rolesOf(userID int64) ([]string, error) {
	rows, err := l.svcCtx.DB.Query(l.ctx,
		`SELECT role_code FROM iam_user_role WHERE user_id = $1 ORDER BY role_code`, userID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	roles := []string{}
	for rows.Next() {
		var code string
		if err := rows.Scan(&code); err != nil {
			return nil, err
		}
		roles = append(roles, code)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	sort.Strings(roles)
	return roles, nil
}

// verifyWithAccountCenter 调用 account_center 的内部接口校验账号密码，返回用户 ID 与用户名。
// 地址从 etcd 监听结果中轮询。调用带共享密钥，account_center 拒绝没有密钥的请求。
func verifyWithAccountCenter(ctx context.Context, svcCtx *svc.ServiceContext, username, password string) (*Identity, error) {
	addr, ok := svcCtx.AccountCenter.Next()
	if !ok {
		return nil, response.NewCodeError(http.StatusServiceUnavailable, response.CodeInternal, "用户服务不可用")
	}

	body, err := json.Marshal(map[string]string{"username": username, "password": password})
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost,
		fmt.Sprintf("http://%s/internal/account/auth/verify", addr), bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set(internalauth.HeaderSecret, svcCtx.Config.InternalSecret)

	client := &http.Client{Timeout: 5 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nil, response.NewCodeError(http.StatusServiceUnavailable, response.CodeInternal, "用户服务不可用")
	}
	defer resp.Body.Close()

	raw, err := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
	if err != nil {
		return nil, err
	}
	if resp.StatusCode == http.StatusUnauthorized {
		return nil, ErrInvalidCredentials
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("iam: account_center verify status %d", resp.StatusCode)
	}

	var env struct {
		Code int `json:"code"`
		Data struct {
			UserID   int64  `json:"userId"`
			Username string `json:"username"`
		} `json:"data"`
	}
	if err := json.Unmarshal(raw, &env); err != nil {
		return nil, fmt.Errorf("iam: decode account_center verify: %w", err)
	}
	if env.Code != response.CodeOK || env.Data.UserID <= 0 {
		return nil, ErrInvalidCredentials
	}
	return &Identity{UserID: env.Data.UserID, Username: env.Data.Username}, nil
}
