import type { Bar } from "@/api";
import type { Indicator, Timeframe } from "../type";

export function average(values: number[], length: number): (number | null)[] {
  let sum = 0;
  return values.map((value, i) => {
    sum += value;
    if (i >= length) sum -= values[i - length];
    return i >= length - 1 ? sum / length : null;
  });
}
export function overlayValues(
  closes: number[],
  overlay: "MA" | "BOLL" | "EMA" | "none",
) {
  if (overlay === "none") return [];
  const colors = ["#d59118", "#6285af", "#9e56a2", "#498641"];
  if (overlay === "BOLL") {
    const mean = average(closes, 20);
    const deviation = mean.map((value, i) =>
      value === null
        ? null
        : Math.sqrt(
            closes
              .slice(i - 19, i + 1)
              .reduce((sum, v) => sum + (v - value) ** 2, 0) / 20,
          ) * 2,
    );
    return [
      { name: "MID", values: mean, color: colors[0] },
      {
        name: "UPPER",
        values: mean.map((value, i) =>
          value === null ? null : value + (deviation[i] ?? 0),
        ),
        color: colors[1],
      },
      {
        name: "LOWER",
        values: mean.map((value, i) =>
          value === null ? null : value - (deviation[i] ?? 0),
        ),
        color: colors[2],
      },
    ];
  }
  return [5, 10, 20, 60].map((period, i) => ({
    name: `${overlay}${period}`,
    values: overlay === "EMA" ? ema(closes, period) : average(closes, period),
    color: colors[i],
  }));
}
function ema(values: number[], length: number): number[] {
  let previous = values[0] ?? 0;
  return values.map((value) => {
    previous += ((value - previous) * 2) / (length + 1);
    return previous;
  });
}
export function macd(bars: Bar[]) {
  const values = bars.map((bar) => bar.close);
  const fast = ema(values, 12),
    slow = ema(values, 26);
  const dif = fast.map((value, i) => value - slow[i]),
    dea = ema(dif, 9);
  return { dif, dea, histogram: dif.map((value, i) => (value - dea[i]) * 2) };
}
export function oscillator(
  bars: Bar[],
  type: Indicator,
): { name: string; values: (number | null)[]; color: string }[] {
  const closes = bars.map((bar) => bar.close);
  if (type === "RSI") {
    const rsi = (length: number) => {
      let gain = 0,
        loss = 0;
      return closes.map((value, i) => {
        if (!i) return null;
        const diff = value - closes[i - 1];
        gain = (gain * (length - 1) + Math.max(0, diff)) / length;
        loss = (loss * (length - 1) + Math.max(0, -diff)) / length;
        return i < length
          ? null
          : loss === 0
            ? 100
            : 100 - 100 / (1 + gain / loss);
      });
    };
    return [
      { name: "RSI6", values: rsi(6), color: "#d79923" },
      { name: "RSI12", values: rsi(12), color: "#668abb" },
    ];
  }
  let k = 50,
    d = 50;
  const ks: number[] = [],
    ds: number[] = [],
    js: number[] = [];
  const values = bars.map((bar, i) => {
    const slice = bars.slice(Math.max(0, i - 8), i + 1);
    const low = Math.min(...slice.map((b) => b.low)),
      high = Math.max(...slice.map((b) => b.high));
    const rsv = high === low ? 50 : ((bar.close - low) / (high - low)) * 100;
    k = (k * 2) / 3 + rsv / 3;
    d = (d * 2) / 3 + k / 3;
    ks.push(k);
    ds.push(d);
    js.push(3 * k - 2 * d);
    if (type === "WR")
      return high === low ? -50 : ((bar.close - high) / (high - low)) * 100;
    const typicals = bars
      .slice(Math.max(0, i - 13), i + 1)
      .map((b) => (b.high + b.low + b.close) / 3);
    const mean = typicals.reduce((a, b) => a + b, 0) / typicals.length;
    const deviation =
      typicals.reduce((a, b) => a + Math.abs(b - mean), 0) / typicals.length;
    return deviation
      ? (typicals[typicals.length - 1] - mean) / (0.015 * deviation)
      : 0;
  });
  return type === "KDJ"
    ? [
        { name: "K", values: ks, color: "#d79923" },
        { name: "D", values: ds, color: "#668abb" },
        { name: "J", values: js, color: "#a663b0" },
      ]
    : [{ name: type, values, color: "#d79923" }];
}
export function aggregateBars(bars: Bar[], period: Timeframe): Bar[] {
  if (period === "day") return bars;
  const grouped = new Map<string, Bar>();
  bars.forEach((bar) => {
    const date = new Date(`${bar.date}T00:00:00Z`);
    const month = date.getUTCMonth();
    if (period === "week")
      date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
    const key =
      period === "week"
        ? date.toISOString().slice(0, 10)
        : period === "year"
          ? `${date.getUTCFullYear()}`
          : `${date.getUTCFullYear()}-${period === "quarter" ? Math.floor(month / 3) : month}`;
    const old = grouped.get(key);
    if (old) {
      old.high = Math.max(old.high, bar.high);
      old.low = Math.min(old.low, bar.low);
      old.close = bar.close;
      old.volume += bar.volume;
      old.amount += bar.amount;
    } else grouped.set(key, { ...bar });
  });
  return [...grouped.values()];
}
export const number = (value: number | undefined, digits = 2) =>
  value === undefined || !Number.isFinite(value)
    ? "—"
    : value.toLocaleString("en-US", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
export function magnitude(value: number | undefined) {
  return value === undefined
    ? "—"
    : Math.abs(value) >= 1e8
      ? `${number(value / 1e8)}亿`
      : Math.abs(value) >= 1e4
        ? `${number(value / 1e4)}万`
        : number(value);
}
