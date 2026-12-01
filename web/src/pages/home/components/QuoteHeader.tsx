import type { Bar, StockItem } from "@/api";
import { number, magnitude } from "../lib/indicators";
import { cn } from "@/lib/utils";

export function QuoteHeader({
  stock,
  bars,
}: {
  stock: StockItem;
  bars: Bar[];
}) {
  const last = bars.at(-1),
    previous = bars.at(-2);
  const delta = last && previous ? last.close - previous.close : undefined;
  const change =
    delta !== undefined && previous
      ? (delta / previous.close) * 100
      : undefined;
  const color = delta !== undefined && delta < 0 ? "down" : "up";
  const entries = [
    ["最高", last?.high, "up"],
    ["今开", last?.open, ""],
    ["成交量", last ? `${magnitude(last.volume / 100)}手` : undefined, ""],
    ["换手率", undefined, ""],
    ["最低", last?.low, "down"],
    ["昨收", previous?.close, ""],
    ["成交额", magnitude(last?.amount), ""],
    ["量比", undefined, ""],
    ["均价", last?.volume ? last.amount / last.volume : undefined, ""],
    ["市盈率", undefined, ""],
    ["总市值", undefined, ""],
    ["流通市值", undefined, ""],
  ];
  return (
    <header className="quote-header flex shrink-0 border-b border-border">
      <div className="quote-primary">
        <h1>
          {stock.name}
          <span>{stock.symbol}</span>
        </h1>
        <div className={cn("quote-value", color)}>
          <strong>{number(last?.close)}</strong>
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
          最新日线 · {last?.date ?? "等待数据"} <span>（北京时间）</span>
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
