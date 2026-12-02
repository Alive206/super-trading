package domain

import (
	"testing"
	"time"

	"super-trading/services/account_center/internal/types"
)

func TestTicketSingleUseAndExpiry(t *testing.T) {
	h := NewRealtimeHub()
	ticket, _, err := h.Ticket(7)
	if err != nil {
		t.Fatal(err)
	}
	if id, ok := h.ConsumeTicket(ticket); !ok || id != 7 {
		t.Fatal("ticket lost identity")
	}
	if _, ok := h.ConsumeTicket(ticket); ok {
		t.Fatal("replayed ticket accepted")
	}
	h.tickets["expired"] = realtimeTicket{userID: 7, expires: time.Now().Add(-time.Second)}
	if _, ok := h.ConsumeTicket("expired"); ok {
		t.Fatal("expired ticket accepted")
	}
}

func TestSubscriptionIsolationAndBackpressure(t *testing.T) {
	h := NewRealtimeHub()
	p := &realtimePeer{symbols: map[string]bool{"600519.SH": true}, out: make(chan []byte, 1), done: make(chan struct{})}
	h.peers[p] = true
	h.Publish([]types.RealtimeSnapshot{{Symbol: "000001.SZ", Quote: map[string]interface{}{"price": 10}}})
	if len(p.out) != 0 {
		t.Fatal("unsubscribed data delivered")
	}
	h.Publish([]types.RealtimeSnapshot{{Symbol: "600519.SH", Quote: map[string]interface{}{"price": 10}}})
	if len(p.out) != 1 {
		t.Fatal("subscribed data missing")
	}
	h.Publish([]types.RealtimeSnapshot{{Symbol: "600519.SH", Quote: map[string]interface{}{"price": 11}}})
	select {
	case <-p.done:
	default:
		t.Fatal("slow client not evicted")
	}
	if len(h.Symbols()) != 0 {
		t.Fatal("disconnected subscriptions leaked")
	}
	if err := h.subscribe(p, []string{"invalid"}); err == nil {
		t.Fatal("invalid symbol accepted")
	}
}
