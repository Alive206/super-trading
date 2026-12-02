package realtime

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"
	"super-trading/pkg/internalauth"
	"super-trading/services/account_center/internal/domain"
	"super-trading/services/account_center/internal/svc"
	"super-trading/services/account_center/internal/types"
)

func TestWebsocketHandshakeSubscriptionAndCleanup(t *testing.T) {
	hub := domain.NewRealtimeHub()
	defer hub.Close()
	ctx := &svc.ServiceContext{Realtime: hub}
	server := httptest.NewServer(internalauth.Middleware("test-internal")(RealtimeConnectHandler(ctx)))
	defer server.Close()
	ticket, _, _ := hub.Ticket(42)
	endpoint := "ws" + strings.TrimPrefix(server.URL, "http") + "?ticket=" + ticket
	headers := http.Header{"Origin": []string{server.URL}, "X-Internal-Secret": []string{"test-internal"}}
	bad := headers.Clone()
	bad.Set("Origin", "https://other.example")
	if conn, _, err := websocket.DefaultDialer.Dial(endpoint, bad); err == nil {
		conn.Close()
		t.Fatal("cross origin accepted")
	}
	missing := headers.Clone()
	missing.Del("X-Internal-Secret")
	if conn, _, err := websocket.DefaultDialer.Dial(endpoint, missing); err == nil {
		conn.Close()
		t.Fatal("missing internal authentication accepted")
	}
	conn, _, err := websocket.DefaultDialer.Dial(endpoint, headers)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if replay, _, err := websocket.DefaultDialer.Dial(endpoint, headers); err == nil {
		replay.Close()
		t.Fatal("ticket replay accepted")
	}
	_ = conn.SetReadDeadline(time.Now().Add(2 * time.Second))
	if err := conn.WriteJSON(map[string]any{"type": "subscribe", "symbols": []string{"600519.SH"}}); err != nil {
		t.Fatal(err)
	}
	var ack map[string]any
	if err := conn.ReadJSON(&ack); err != nil || ack["type"] != "subscribed" {
		t.Fatalf("subscription ack: %v %v", ack, err)
	}
	hub.Publish([]types.RealtimeSnapshot{{Symbol: "600519.SH", Quote: map[string]interface{}{"price": 123}}})
	var snapshot map[string]any
	if err := conn.ReadJSON(&snapshot); err != nil || snapshot["symbol"] != "600519.SH" {
		t.Fatalf("snapshot: %v %v", snapshot, err)
	}
	_ = conn.Close()
	deadline := time.Now().Add(time.Second)
	for len(hub.Symbols()) != 0 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if len(hub.Symbols()) != 0 {
		t.Fatal("subscription leaked after disconnect")
	}
}
