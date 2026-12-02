package realtime

import (
	"context"
	"github.com/gorilla/websocket"
	"github.com/zeromicro/go-zero/rest/httpx"
	"net/http"
	"net/url"
	"strings"
	"super-trading/pkg/response"
	"time"

	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"

	"github.com/zeromicro/go-zero/core/logx"
)

type RealtimeConnectLogic struct {
	logx.Logger
	ctx    context.Context
	svcCtx *svc.ServiceContext
}

func NewRealtimeConnectLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RealtimeConnectLogic {
	return &RealtimeConnectLogic{
		Logger: logx.WithContext(ctx),
		ctx:    ctx,
		svcCtx: svcCtx,
	}
}

func (l *RealtimeConnectLogic) RealtimeConnect(w http.ResponseWriter, r *http.Request, req *types.RealtimeConnectReq) {
	// A browser must originate on the same public host. Only Traefik supplies the internal secret.
	origin, err := url.Parse(r.Header.Get("Origin"))
	if err != nil || (origin.Scheme != "http" && origin.Scheme != "https") || !strings.EqualFold(origin.Host, r.Host) {
		httpx.ErrorCtx(l.ctx, w, response.NewCodeError(403, 40300, "行情连接来源不匹配"))
		return
	}
	if !websocket.IsWebSocketUpgrade(r) {
		httpx.ErrorCtx(l.ctx, w, response.NewCodeError(400, response.CodeBadRequest, "需要WebSocket连接"))
		return
	}
	userID, ok := l.svcCtx.Realtime.ConsumeTicket(req.Ticket)
	if !ok {
		httpx.ErrorCtx(l.ctx, w, response.NewCodeError(401, response.CodeUnauthorized, "行情连接凭证已失效"))
		return
	}
	upgrader := websocket.Upgrader{HandshakeTimeout: 5 * time.Second, CheckOrigin: func(*http.Request) bool { return true }}
	conn, err := upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	} // Upgrade has already written its error response.
	l.svcCtx.Realtime.Serve(conn, userID)
}
