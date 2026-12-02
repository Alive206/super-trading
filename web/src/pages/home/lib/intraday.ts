import type { Bar, MinutePoint } from "../../../api.ts";
export function minuteBars(points: MinutePoint[]): Bar[] {
  return points.map((p) => ({ date: new Date(p.time + 8 * 3600_000).toISOString().slice(0, 10), open: p.price, high: p.price, low: p.price, close: p.price, volume: p.volume, amount: p.amount }));
}
export function percentChange(price: number, previousClose: number | null): number | null {
  return previousClose != null && previousClose > 0 && Number.isFinite(previousClose) ? (price / previousClose - 1) * 100 : null;
}
export function priceBounds(values: number[], baseline: number | null): [number, number] {
  const min = Math.min(...values), max = Math.max(...values);
  if (baseline != null && baseline > 0) {
    const range = Math.max(Math.abs(max - baseline), Math.abs(min - baseline), baseline * .001) * 1.08;
    return [baseline - range, baseline + range];
  }
  const padding = Math.max((max - min) * .08, max * .001, .001);
  return [min - padding, max + padding];
}
export function minuteSlots(points: MinutePoint[]): number[] {
  const dates = new Map<string, number>();
  return points.map((point) => {
    const local = new Date(point.time + 8 * 3600_000), date = local.toISOString().slice(0, 10);
    if (!dates.has(date)) dates.set(date, dates.size);
    const minute = local.getUTCHours() * 60 + local.getUTCMinutes();
    return dates.get(date)! * 242 + (minute <= 690 ? minute - 570 : minute - 780 + 121);
  });
}
