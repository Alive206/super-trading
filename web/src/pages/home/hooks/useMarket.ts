import { useCallback, useEffect, useRef, useState } from "react";
import {
  addToWatchlist,
  removeFromWatchlist,
  searchStocks,
  getWatchlist,
  getBars,
  getBarResult,
  syncStock,
  errorMessage,
  type StockItem,
  type Bar,
  type Adjust,
} from "@/api";

export function useMarket() {
  const [stocks, setStocks] = useState<StockItem[]>([]);
  const [watchlist, setWatchlist] = useState<string[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const selected = stocks.find((stock) => stock.symbol === selectedSymbol) ?? null;
  const setSelected = (stock: StockItem | null) => setSelectedSymbol(stock?.symbol ?? null);
  const [bars, setBars] = useState<Bar[]>([]);
  const [barsScope, setBarsScope] = useState("");
  const [actualAdjust, setActualAdjust] = useState<Adjust>("raw");
  const [hasMore, setHasMore] = useState(true);
  const [historyBoundary, setHistoryBoundary] = useState<{ historyStart?: string | null; listingDate?: string | null }>({});
  const [quotes, setQuotes] = useState<Record<string, Bar[]>>({});
  const [query, setQuery] = useState("");
  const [adjust, setAdjust] = useState<Adjust>("qfq");
  const [loading, setLoading] = useState(true);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  const [busySymbol, setBusySymbol] = useState("");
  const requestRef = useRef(0);
  const watchBusyRef = useRef(false);
  useEffect(() => {
    let stale = false;
    getWatchlist()
      .then((symbols) => {
        if (!stale) {
          setWatchlist(symbols);
          setSelectedSymbol((current) => current ?? symbols[0] ?? null);
          setStocks((old) => [
            ...old,
            ...symbols
              .filter((symbol) => !old.some((s) => s.symbol === symbol))
              .map((symbol) => ({
                symbol,
                name: symbol,
                exchange: symbol.split(".")[1],
                pinyinAbbr: "",
              })),
          ]);
        }
      })
      .catch((e) => {
        if (!stale) setError(errorMessage(e));
      });
    return () => {
      stale = true;
    };
  }, []);
  useEffect(() => {
    let stale = false;
    const timer = setTimeout(() => {
      if (!query.trim()) {
        setSearching(false);
        return;
      }
      setSearching(true);
      searchStocks(query.trim())
        .then((items) => {
          if (!stale) {
            setSelectedSymbol((current) => current ?? items[0]?.symbol ?? null);
            setStocks((old) => [
              ...items,
              ...old.filter(
                (s) => !items.some((item) => s.symbol === item.symbol),
              ),
            ]);
          }
        })
        .catch((e) => {
          if (!stale) setError(errorMessage(e));
        })
        .finally(() => {
          if (!stale) setSearching(false);
        });
    }, 250);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [query]);
  useEffect(() => {
    if (!watchlist.length) return;
    let stale = false,
      next = 0;
    async function hydrate() {
      while (!stale && next < watchlist.length) {
        const symbol = watchlist[next++];
        const results = await Promise.allSettled([
          searchStocks(symbol.split(".")[0]),
          getBars(symbol, "day", "raw", 2),
        ]);
        if (stale) return;
        const [details, prices] = results;
        if (details.status === "fulfilled") {
          const stock = details.value.find((s) => s.symbol === symbol);
          if (stock)
            setStocks((old) =>
              old.map((s) => (s.symbol === symbol ? stock : s)),
            );
        }
        if (prices.status === "fulfilled")
          setQuotes((old) => ({ ...old, [symbol]: prices.value }));
      }
    }
    void Promise.allSettled(
      Array.from({ length: Math.min(3, watchlist.length) }, hydrate),
    );
    return () => {
      stale = true;
    };
  }, [watchlist]);
  const refresh = useCallback(
    async (sync = false) => {
      const id = ++requestRef.current;
      if (!selectedSymbol) {
        setBars([]);
        setBarsScope("");
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      try {
        if (sync) await syncStock(selectedSymbol);
        const result = await getBarResult(selectedSymbol, "day", adjust);
        if (id !== requestRef.current) return;
        const values = result.bars;
        setBars(values);
        setActualAdjust(adjust === "qfq" && result.adjusted ? "qfq" : "raw");
        setHasMore(result.hasMore ?? false);
        setHistoryBoundary({historyStart: result.historyStart, listingDate: result.listingDate});
        if (result.cacheWarning) setError(result.cacheWarning);
        setBarsScope(`${selectedSymbol}:${adjust}`);
        setQuotes((old) => ({ ...old, [selectedSymbol]: values }));
      } catch (e) {
        if (id === requestRef.current) {
          setError(errorMessage(e));
          setBars([]);
        }
      } finally {
        if (id === requestRef.current) setLoading(false);
      }
    },
    [selectedSymbol, adjust],
  );
  useEffect(() => {
    const activeRequest = requestRef;
    const timer = setTimeout(() => void refresh(), 0);
    return () => {
      clearTimeout(timer);
      activeRequest.current++;
    };
  }, [refresh]);
  async function toggleWatch(symbol: string) {
    if (watchBusyRef.current) return;
    watchBusyRef.current = true;
    setBusySymbol(symbol);
    try {
      const next = await (watchlist.includes(symbol)
          ? removeFromWatchlist(symbol)
          : addToWatchlist(symbol));
      setWatchlist(next);
      if (!selectedSymbol || (selectedSymbol === symbol && !next.includes(symbol)))
        setSelectedSymbol(next[0] ?? null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      watchBusyRef.current = false;
      setBusySymbol("");
    }
  }
  const loadMore = useCallback(async (before: string) => {
    if (!selectedSymbol) return { bars: [], hasMore: false };
    const result = await getBarResult(selectedSymbol, "day", actualAdjust, 500, before);
    if (actualAdjust === "qfq" && !result.adjusted && result.bars.length)
      throw new Error("更早历史缺少复权因子，请切换不复权后继续查看");
    return result;
  }, [selectedSymbol, actualAdjust]);
  return {
    stocks,
    watchlist,
    selected,
    setSelected,
    bars,
    barsScope,
    actualAdjust,
    hasMore,
    historyBoundary,
    loadMore,
    quotes,
    query,
    setQuery,
    adjust,
    setAdjust,
    loading,
    searching,
    error,
    refresh,
    toggleWatch,
    busySymbol,
  };
}
export type MarketState = ReturnType<typeof useMarket>;
