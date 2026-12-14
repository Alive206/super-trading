import { createRealtimeTicket } from '@/api';
import type { IntradayData, LiveQuote } from '@/api';

export interface MarketSnapshot {
  type: 'snapshot';
  symbol: string;
  quote?: LiveQuote;
  intraday?: IntradayData;
  updatedAt: number;
}

// Each reconnect obtains a new one-use ticket. The long-lived JWT stays in HTTP headers.
export function subscribeMarket(symbol: string | string[], onSnapshot: (data: MarketSnapshot) => void,
  onHealth: (healthy: boolean) => void, options: { quoteOnly?: boolean } = {}) {
  const symbols = [...new Set(typeof symbol === 'string' ? [symbol] : symbol)].slice(0, 50);
  const ready = new Set<string>();
  let stopped = false;
  let socket: WebSocket | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let watchdog: ReturnType<typeof setTimeout> | undefined;
  let attempt = 0;
  function reconnect() {
    clearTimeout(watchdog);
    ready.clear();
    onHealth(false);
    if (!stopped) timer = setTimeout(() => void connect(), Math.min(30_000, 1000 * 2 ** Math.min(attempt++, 5)));
  }
  async function connect() {
    try {
      const { ticket } = await createRealtimeTicket();
      if (stopped) return;
      if (!ticket) throw new Error('行情连接凭证缺失');
      const url = new URL('/v1/account/realtime/ws', window.location.href);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      url.searchParams.set('ticket', ticket);
      const current = new WebSocket(url);
      socket = current;
      const watch = () => {
        clearTimeout(watchdog);
        watchdog = setTimeout(() => { onHealth(false); current.close(); }, 45_000);
      };
      watch();
      current.onopen = () => current.send(JSON.stringify({ type: 'subscribe', symbols }));
      current.onmessage = (event) => {
        if (stopped) return;
        try {
          const message = JSON.parse(String(event.data));
          if (message.type === 'snapshot' && symbols.includes(message.symbol)) {
            onSnapshot(message as MarketSnapshot);
            // Partial snapshots keep HTTP fallback active to retry missing data.
            if (message.quote && (options.quoteOnly || message.intraday)) ready.add(message.symbol);
            else ready.delete(message.symbol);
            onHealth(ready.size === symbols.length);
            attempt = 0;
            watch();
          }
        } catch { /* Snapshot watchdog restores HTTP updates even if heartbeats continue. */ }
      };
      current.onerror = () => current.close();
      current.onclose = reconnect;
    } catch { if (!stopped) reconnect(); }
  }
  void connect();
  return () => {
    stopped = true;
    clearTimeout(timer);
    clearTimeout(watchdog);
    if (socket) { socket.onclose = null; socket.close(); }
  };
}
