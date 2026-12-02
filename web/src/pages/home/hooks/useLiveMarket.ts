import { useEffect, useState } from "react";
import { errorMessage, getIntraday, getQuote } from "@/api";
import type { IntradayData, LiveQuote, MinutePoint } from "@/api";
import { subscribeMarket } from '../lib/realtime';

export function useLiveMarket(symbol: string | null, fiveDays: boolean) {
  const [snapshot, setSnapshot] = useState<{
    symbol: string; data: IntradayData; quote: LiveQuote | null; points: MinutePoint[]; fiveDays: boolean;
  } | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!symbol) return;
    let stale = false;
    let pending = false;
    let healthy = false;
    let liveRevision = 0;
    let latestQuote: LiveQuote | null = null;
    let quoteRevision = 0;
    const historical = new Map<string, IntradayData>();
    async function pointsFor(data: IntradayData) {
      const days = fiveDays ? data.availableDates.slice(-5).filter((date) => date !== data.date) : [];
      const history = await Promise.all(days.map(async (date) => {
        if (!historical.has(date)) historical.set(date, await getIntraday(symbol!, date));
        return historical.get(date)!;
      }));
      return [...history.flatMap((item) => item.points), ...data.points].sort((a, b) => a.time - b.time);
    }
    async function refresh() {
      if (pending || healthy || document.visibilityState === "hidden") return;
      pending = true;
      const startedRevision = liveRevision;
      const startedQuoteRevision = quoteRevision;
      try {
        const [data, quote] = await Promise.allSettled([getIntraday(symbol!), getQuote(symbol!)]);
        if (data.status === "rejected") throw data.reason;
        const points = await pointsFor(data.value);
        if (!stale && startedRevision === liveRevision) {
          setSnapshot({ symbol: symbol!, data: data.value,
            quote: quoteRevision !== startedQuoteRevision ? latestQuote : quote.status === "fulfilled" ? quote.value : latestQuote,
            points, fiveDays });
          setError("");
        }
      } catch (err) { if (!stale) setError(errorMessage(err)); }
      finally { pending = false; }
    }
    void refresh();
    const unsubscribe = subscribeMarket(symbol, (message) => {
      if (message.quote) { latestQuote = message.quote; quoteRevision++; }
      if (message.intraday) {
        const version = ++liveRevision;
        const data = message.intraday;
        void pointsFor(data).then((points) => {
          if (stale || version !== liveRevision) return;
          setSnapshot((previous) => ({ symbol, data, points, fiveDays,
            quote: message.quote ?? (previous?.symbol === symbol ? previous.quote : null) }));
          setError('');
        }).catch((err: unknown) => { healthy = false; if (!stale) setError(errorMessage(err)); });
      } else if (message.quote) {
        setSnapshot((previous) => previous?.symbol === symbol ? { ...previous, quote: message.quote! } : previous);
      }
    }, (value) => { healthy = value; });
    const timer = window.setInterval(() => void refresh(), 15_000);
    const visible = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", visible);
    return () => { stale = true; unsubscribe(); clearInterval(timer); document.removeEventListener("visibilitychange", visible); };
  }, [symbol, fiveDays, revision]);
  const current = snapshot?.symbol === symbol && snapshot.fiveDays === fiveDays ? snapshot : null;
  return { data: current?.data, quote: current?.quote ?? null, points: current?.points ?? [], error,
    retry: () => setRevision((value) => value + 1) };
}
