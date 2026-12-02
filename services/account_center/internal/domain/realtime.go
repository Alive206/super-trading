package domain

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"regexp"
	"sort"
	"sync"
	"time"

	"github.com/gorilla/websocket"
	"super-trading/services/account_center/internal/types"
)

var stockSymbol = regexp.MustCompile(`^[0-9]{6}\.(SH|SZ|BJ)$`)

type realtimeTicket struct {
	userID  int64
	expires time.Time
}

type realtimePeer struct {
	userID  int64
	symbols map[string]bool
	out     chan []byte
	done    chan struct{}
}

// RealtimeHub owns ephemeral tickets and subscriptions for this account_center instance.
// A single writer owns each websocket; closing done never races with sending to out.
type RealtimeHub struct {
	mu      sync.Mutex
	tickets map[string]realtimeTicket
	peers   map[*realtimePeer]bool
	latest  map[string][]byte
	closed  bool
}

func NewRealtimeHub() *RealtimeHub {
	return &RealtimeHub{tickets: make(map[string]realtimeTicket), peers: make(map[*realtimePeer]bool), latest: make(map[string][]byte)}
}

func (h *RealtimeHub) Ticket(userID int64) (string, int64, error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	now := time.Now()
	for key, ticket := range h.tickets {
		if !ticket.expires.After(now) {
			delete(h.tickets, key)
		}
	}
	count := 0
	for _, ticket := range h.tickets {
		if ticket.userID == userID {
			count++
		}
	}
	if h.closed || len(h.tickets) >= 4096 || count >= 5 {
		return "", 0, errors.New("行情连接凭证过多，请稍后重试")
	}
	var buf [32]byte
	if _, err := rand.Read(buf[:]); err != nil {
		return "", 0, err
	}
	key, expires := hex.EncodeToString(buf[:]), now.Add(30*time.Second)
	h.tickets[key] = realtimeTicket{userID: userID, expires: expires}
	return key, expires.UnixMilli(), nil
}

func (h *RealtimeHub) ConsumeTicket(key string) (int64, bool) {
	h.mu.Lock()
	defer h.mu.Unlock()
	ticket, ok := h.tickets[key]
	delete(h.tickets, key)
	return ticket.userID, ok && !h.closed && time.Now().Before(ticket.expires)
}

func (h *RealtimeHub) removeLocked(peer *realtimePeer) {
	if h.peers[peer] {
		delete(h.peers, peer)
		close(peer.done)
	}
	// Cache only symbols with active subscribers, so it cannot grow across browsing history.
	for symbol := range h.latest {
		active := false
		for p := range h.peers {
			if p.symbols[symbol] {
				active = true
				break
			}
		}
		if !active {
			delete(h.latest, symbol)
		}
	}
}

func (h *RealtimeHub) enqueueLocked(peer *realtimePeer, data []byte) {
	select {
	case peer.out <- data:
	default:
		h.removeLocked(peer)
	}
}

func (h *RealtimeHub) subscribe(peer *realtimePeer, symbols []string) error {
	if len(symbols) > 50 {
		return errors.New("最多订阅50个标的")
	}
	set := make(map[string]bool)
	for _, symbol := range symbols {
		if !stockSymbol.MatchString(symbol) {
			return errors.New("标的代码格式错误")
		}
		set[symbol] = true
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	if !h.peers[peer] {
		return errors.New("连接已关闭")
	}
	peer.symbols = set
	ack, _ := json.Marshal(map[string]any{"type": "subscribed", "symbols": symbols})
	h.enqueueLocked(peer, ack)
	for symbol := range set {
		if data := h.latest[symbol]; data != nil && h.peers[peer] {
			h.enqueueLocked(peer, data)
		}
	}
	for symbol := range h.latest {
		active := false
		for p := range h.peers {
			if p.symbols[symbol] {
				active = true
				break
			}
		}
		if !active {
			delete(h.latest, symbol)
		}
	}
	return nil
}

func (h *RealtimeHub) Symbols() []string {
	h.mu.Lock()
	defer h.mu.Unlock()
	set := make(map[string]bool)
	for p := range h.peers {
		for symbol := range p.symbols {
			set[symbol] = true
		}
	}
	out := make([]string, 0, len(set))
	for symbol := range set {
		out = append(out, symbol)
	}
	sort.Strings(out)
	return out
}

func (h *RealtimeHub) Publish(snapshots []types.RealtimeSnapshot) int {
	h.mu.Lock()
	defer h.mu.Unlock()
	accepted := 0
	for _, snapshot := range snapshots {
		if !stockSymbol.MatchString(snapshot.Symbol) || (len(snapshot.Quote) == 0 && len(snapshot.Intraday) == 0) {
			continue
		}
		data, err := json.Marshal(struct {
			Type string `json:"type"`
			types.RealtimeSnapshot
		}{"snapshot", snapshot})
		if err != nil {
			continue
		}
		active := false
		for p := range h.peers {
			if p.symbols[snapshot.Symbol] {
				h.enqueueLocked(p, data)
				active = active || h.peers[p]
			}
		}
		if active {
			h.latest[snapshot.Symbol] = data
		}
		accepted++
	}
	return accepted
}

func (h *RealtimeHub) Close() {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.closed = true
	for p := range h.peers {
		h.removeLocked(p)
	}
	clear(h.tickets)
}

func (h *RealtimeHub) Serve(conn *websocket.Conn, userID int64) {
	p := &realtimePeer{userID: userID, symbols: make(map[string]bool), out: make(chan []byte, 64), done: make(chan struct{})}
	h.mu.Lock()
	count := 0
	for peer := range h.peers {
		if peer.userID == userID {
			count++
		}
	}
	if h.closed || count >= 5 || len(h.peers) >= 2048 {
		h.mu.Unlock()
		conn.Close()
		return
	}
	h.peers[p] = true
	h.mu.Unlock()
	defer func() { h.mu.Lock(); h.removeLocked(p); h.mu.Unlock(); conn.Close() }()
	// Clear the HTTP server's handshake deadline before applying heartbeat deadlines.
	_ = conn.UnderlyingConn().SetDeadline(time.Time{})
	conn.SetReadLimit(8192)
	_ = conn.SetReadDeadline(time.Now().Add(60 * time.Second))
	conn.SetPongHandler(func(string) error { return conn.SetReadDeadline(time.Now().Add(60 * time.Second)) })
	writerDone := make(chan struct{})
	go func() {
		defer close(writerDone)
		defer conn.Close()
		ping := time.NewTicker(20 * time.Second)
		defer ping.Stop()
		lifetime := time.NewTimer(time.Hour)
		defer lifetime.Stop()
		for {
			select {
			case <-p.done:
				return
			case <-lifetime.C:
				return
			case <-ping.C:
				if conn.WriteControl(websocket.PingMessage, nil, time.Now().Add(5*time.Second)) != nil {
					return
				}
				_ = conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
				if conn.WriteMessage(websocket.TextMessage, []byte(`{"type":"heartbeat"}`)) != nil {
					return
				}
			case data := <-p.out:
				_ = conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
				if conn.WriteMessage(websocket.TextMessage, data) != nil {
					return
				}
			}
		}
	}()
	for {
		var message struct {
			Type    string   `json:"type"`
			Symbols []string `json:"symbols"`
		}
		if err := conn.ReadJSON(&message); err != nil {
			break
		}
		var err error
		if message.Type != "subscribe" {
			err = errors.New("不支持的行情消息")
		} else {
			err = h.subscribe(p, message.Symbols)
		}
		if err != nil {
			data, _ := json.Marshal(map[string]string{"type": "error", "message": err.Error()})
			h.mu.Lock()
			if h.peers[p] {
				h.enqueueLocked(p, data)
			}
			h.mu.Unlock()
		}
	}
	h.mu.Lock()
	h.removeLocked(p)
	h.mu.Unlock()
	<-writerDone
}
