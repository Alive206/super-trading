import type { DepthLevel, LiveQuote } from "@/api";
import { number } from "../lib/indicators";
import { cn } from "@/lib/utils";

const names = ["一", "二", "三", "四", "五"];

export function OrderBook({ quote }: { quote: LiveQuote | null }) {
  const levels = (rows: DepthLevel[] | undefined, sell: boolean) =>
    (sell ? [5, 4, 3, 2, 1] : [1, 2, 3, 4, 5]).map((level) => {
      const row = rows?.find((item) => item.level === level);
      const price = row?.price != null && row.price > 0 ? row.price : null;
      const volume = price != null && row?.volume != null && row.volume >= 0
        ? row.volume / 100 : null;
      const color = price == null || quote?.previousClose == null ? undefined
        : price > quote.previousClose ? "up" : price < quote.previousClose ? "down" : undefined;
      return <div className="order-book-row" key={level}>
        <span className="order-book-level">{sell ? "卖" : "买"}{names[level - 1]}</span>
        <span className={cn("order-book-price", color)}>{number(price ?? undefined)}</span>
        <span>{number(volume ?? undefined, volume != null && !Number.isInteger(volume) ? 2 : 0)}</span>
      </div>;
    });
  return <aside className="order-book" aria-label="五档行情">
    <h2>五档行情</h2>
    <div className="order-book-columns"><span>档位</span><span>价格</span><span>数量（手）</span></div>
    <div className="order-book-side" aria-label="卖盘">{levels(quote?.asks, true)}</div>
    <div className="order-book-last">
      <span>最新</span><strong className={cn(quote?.change != null && (quote.change > 0 ? "up" : quote.change < 0 ? "down" : ""))}>{number(quote?.price ?? undefined)}</strong>
    </div>
    <div className="order-book-side" aria-label="买盘">{levels(quote?.bids, false)}</div>
    <p className="order-book-time">{quote ? `${new Date(quote.fetchedAt).toLocaleTimeString("zh-CN", {timeZone:"Asia/Shanghai",hour12:false})} 更新` : "五档数据暂不可用"}</p>
  </aside>;
}
