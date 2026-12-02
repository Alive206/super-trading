import type { Bar, StockItem, LiveQuote } from "@/api";
import { number, magnitude } from "../lib/indicators";
import { cn } from "@/lib/utils";

export function QuoteHeader({
  stock,
  bars,
  quote,
}: {
  stock: StockItem | null;
  bars: Bar[];
  quote: LiveQuote | null;
}) {
  const last = bars.at(-1),
    previous = bars.at(-2);
  const delta = quote?.change ?? (last && previous ? last.close - previous.close : undefined);
  const change =
    quote?.changePct ?? (delta !== undefined && previous
      ? (delta / previous.close) * 100
      : undefined);
  const color = delta !== undefined && delta < 0 ? "down" : "up";
  const entries = [
    ["最高", quote?.high ?? last?.high, "up"],
    ["今开", quote?.open ?? last?.open, ""],
    ["成交量", quote?.volume != null ? `${magnitude(quote.volume / 100)}手` : last ? `${magnitude(last.volume / 100)}手` : undefined, ""],
    ["换手率", quote?.turnoverRate != null ? `${number(quote.turnoverRate)}%` : undefined, ""],
    ["最低", quote?.low ?? last?.low, "down"],
    ["昨收", quote?.previousClose ?? previous?.close, ""],
    ["成交额", magnitude(quote?.amount ?? last?.amount), ""],
    ["量比", quote?.volumeRatio ?? undefined, ""],
    ["均价", quote?.average ?? (quote?.volume && quote.amount != null ? quote.amount / quote.volume : !quote && last?.volume ? last.amount / last.volume : undefined), ""],
    ["市盈率", quote?.pe ?? undefined, ""],
    ["总市值", magnitude(quote?.marketCap ?? undefined), ""],
    ["流通市值", magnitude(quote?.floatMarketCap ?? undefined), ""],
  ];
  return (
    <header className="quote-header flex shrink-0 border-b border-border">
      <div className="quote-primary">
        <h1>
          {stock?.name ?? "请选择股票"}
          <span>{stock?.symbol}</span>
        </h1>
        <div className={cn("quote-value", color)}>
          <strong>{number(quote?.price ?? last?.close)}</strong>
          <span>
            {delta === undefined
              ? "—"
              : `${delta >= 0 ? "+" : ""}${number(delta)}`}
          </span>
          <span>
            {change === undefined
              ? "—"
              : `${change >= 0 ? "+" : ""}${number(change)}%`}
          </span>
        </div>
        <p>
          {quote ? `最新行情 · ${new Date(quote.fetchedAt).toLocaleTimeString("zh-CN", {timeZone: "Asia/Shanghai", hour12: false})}` : `最新日线 · ${last?.date ?? "等待数据"}`} <span>（北京时间）</span>
        </p>
      </div>
      <dl className="quote-metrics">
        {entries.map(([label, value, className]) => (
          <div key={String(label)}>
            <dt>{label}</dt>
            <dd className={String(className)}>
              {typeof value === "number" ? number(value) : (value ?? "—")}
            </dd>
          </div>
        ))}
      </dl>
    </header>
  );
}
