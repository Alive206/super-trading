export const fibRatios = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1, 1.618];
// Zero is the second (end) anchor, one the first (start) anchor.
export function fibonacciLevels(start: number, end: number) {
  return fibRatios.map((ratio) => ({
    ratio,
    value: end + (start - end) * ratio,
  }));
}
export function rangeMeasurement(
  start: { timestamp?: number; dataIndex?: number; value?: number },
  end: { timestamp?: number; dataIndex?: number; value?: number },
  timestamps?: number[],
) {
  const delta = (end.value ?? 0) - (start.value ?? 0);
  const resolveIndex = (point: { timestamp?: number; dataIndex?: number }) => {
    if (point.dataIndex !== undefined) return point.dataIndex;
    const index =
      point.timestamp === undefined
        ? -1
        : (timestamps?.indexOf(point.timestamp) ?? -1);
    return index >= 0 ? index : undefined;
  };
  const startIndex = resolveIndex(start),
    endIndex = resolveIndex(end);
  return {
    delta,
    percent: start.value ? (delta / Math.abs(start.value)) * 100 : null,
    bars:
      startIndex === undefined || endIndex === undefined
        ? null
        : Math.abs(endIndex - startIndex) + 1,
    days:
      start.timestamp === undefined || end.timestamp === undefined
        ? null
        : Math.round(Math.abs(end.timestamp - start.timestamp) / 86400000),
  };
}
