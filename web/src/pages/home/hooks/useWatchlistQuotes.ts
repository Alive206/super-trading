import { useEffect, useState } from "react";
import { getQuote, type LiveQuote } from "@/api";
import { subscribeMarket } from "../lib/realtime";

export function useWatchlistQuotes(symbols: string[]) {
  const [quotes, setQuotes] = useState<Record<string, LiveQuote>>({});
  const key = [...new Set(symbols)].sort().join(",");
  useEffect(() => {
    if (!key) return;
    const watched = key.split(",");
    let stopped = false;
    let pending = false;
    const pushedAt = new Map<string, number>();
    const versions = new Map<string, number>();
    function update(quote: LiveQuote) {
      if (stopped || quote.price == null) return;
      setQuotes(previous => {
        if (previous[quote.symbol]?.fetchedAt > quote.fetchedAt) return previous;
        return { ...previous, [quote.symbol]: quote };
      });
    }
    async function refresh() {
      if (stopped || pending || document.visibilityState === "hidden") return;
      pending = true;
      const queue = watched.filter(symbol => Date.now() - (pushedAt.get(symbol) ?? 0) >= 45_000);
      let next = 0;
      async function worker() {
        while (!stopped && next < queue.length) {
          const symbol = queue[next++];
          const version = versions.get(symbol) ?? 0;
          try {
            const quote = await getQuote(symbol);
            if (version === (versions.get(symbol) ?? 0)) update(quote);
          } catch { /* Preserve the last real quote; the next polling cycle retries. */ }
        }
      }
      try { await Promise.all(Array.from({ length: Math.min(3, queue.length) }, worker)); }
      finally { pending = false; }
    }
    const unsubscribers = Array.from({ length: Math.ceil(watched.length / 50) }, (_, index) =>
      subscribeMarket(watched.slice(index * 50, (index + 1) * 50), snapshot => {
        if (snapshot.quote?.price == null) return;
        pushedAt.set(snapshot.symbol, Date.now());
        versions.set(snapshot.symbol, (versions.get(snapshot.symbol) ?? 0) + 1);
        update(snapshot.quote);
      }, () => { /* Each stock's snapshot age controls its own HTTP fallback. */ }, { quoteOnly: true }));
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15_000);
    const visible = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", visible);
    return () => {
      stopped = true;
      unsubscribers.forEach(unsubscribe => unsubscribe());
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [key]);
  return quotes;
}
