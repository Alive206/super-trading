import type { Bar } from "@/api";
import type { KLineData, Period } from "klinecharts";
import type { Timeframe } from "@/pages/home/type";

export function chartData(bars: Bar[]): KLineData[] {
  return bars.map((b) => ({
    timestamp: Date.parse(`${b.date}T00:00:00+08:00`),
    open: b.open,
    high: b.high,
    low: b.low,
    close: b.close,
    volume: b.volume,
    turnover: b.amount,
  }));
}
export function chartPeriod(period: Timeframe): Period {
  return period === "quarter"
    ? { type: "month", span: 3 }
    : { type: period, span: 1 };
}
