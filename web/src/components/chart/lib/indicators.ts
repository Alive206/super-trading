import {
  registerIndicator,
  type KLineData,
  type IndicatorFigure,
  type DeepPartial,
  type Styles,
} from "klinecharts";
import type { Bar } from "@/api";
import {
  average,
  macd,
  oscillator,
  overlayValues,
} from "@/pages/home/lib/indicators";

const colors = ["#d59118", "#6285af", "#9e56a2", "#498641"];
let registered = false;
const asBars = (data: KLineData[]): Bar[] =>
  data.map((b) => ({
    date: "",
    open: b.open,
    high: b.high,
    low: b.low,
    close: b.close,
    volume: b.volume ?? 0,
    amount: b.turnover ?? 0,
  }));
const resultRows = (series: { values: (number | null)[] }[], count: number) =>
  Array.from({ length: count }, (_, i) =>
    Object.fromEntries(
      series.flatMap((s, j) =>
        s.values[i] == null ? [] : [[`v${j}`, s.values[i]]],
      ),
    ),
  );
const lines = (names: string[]): IndicatorFigure<Record<string, number>>[] =>
  names.map((title, i) => ({
    key: `v${i}`,
    title: `${title}: `,
    type: "line",
    styles: () => ({ color: colors[i], size: 1 }),
  }));
export function registerStockIndicators() {
  if (registered) return;
  registered = true;
  registerIndicator({
    name: "ST_TIME_AXIS",
    precision: 0,
    figures: [],
    calc: () => [],
    createTooltipDataSource: () => ({
      name: "", calcParamsText: "", features: [], legends: [],
    }),
    draw: ({ ctx, chart, bounding, xAxis }) => {
      const { tickText, axisLine } = chart.getStyles().xAxis;
      const top = bounding.height - 24;
      ctx.save();
      ctx.fillStyle = "#141414";
      ctx.fillRect(0, top, bounding.width, 24);
      ctx.strokeStyle = axisLine.color;
      ctx.beginPath();
      ctx.moveTo(0, top + 0.5);
      ctx.lineTo(bounding.width, top + 0.5);
      ctx.stroke();
      ctx.font = `${tickText.weight} ${tickText.size}px ${tickText.family}`;
      ctx.fillStyle = tickText.color;
      ctx.textBaseline = "middle";
      // Reuse the shared axis ticks so dates stay aligned through zoom and scroll.
      for (const tick of xAxis.getTicks()) {
        const width = ctx.measureText(tick.text).width;
        const left = Math.max(2, Math.min(tick.coord - width / 2, bounding.width - width - 2));
        ctx.fillText(tick.text, left, top + 12);
      }
      ctx.restore();
      return true;
    },
  });
  for (const name of ["MA", "EMA", "BOLL"] as const) {
    registerIndicator<Record<string, number>>({
      name: `ST_${name}`,
      shortName: name,
      series: "price",
      precision: 2,
      createTooltipDataSource: () => ({
        name: "",
        calcParamsText: "",
        features: [],
        legends: [],
      }),
      figures: lines(
        name === "BOLL"
          ? ["MID", "UPPER", "LOWER"]
          : [5, 10, 20, 60].map((p) => `${name}${p}`),
      ),
      calc: (data) =>
        resultRows(
          overlayValues(
            data.map((b) => b.close),
            name,
          ),
          data.length,
        ),
    });
  }
  registerIndicator<Record<string, number>>({
    name: "ST_VOLUME",
    shortName: "成交量(手)",
    series: "volume",
    precision: 0,
    minValue: 0,
    shouldFormatBigNumber: true,
    figures: [
      {
        key: "volume",
        title: "VOL: ",
        type: "bar",
        baseValue: 0,
        styles: ({ data }) => ({
          color: data.current?.up ? "#bf443d" : "#4b8d40",
          style: "fill",
        }),
      },
      ...lines(["MA5", "MA10"]),
    ],
    calc: (data) => {
      const volumes = data.map((b) => (b.volume ?? 0) / 100),
        ma = resultRows(
          [5, 10].map((p) => ({ values: average(volumes, p) })),
          data.length,
        );
      return data.map((b, i) => ({
        ...ma[i],
        volume: volumes[i],
        up: b.close >= b.open ? 1 : 0,
      }));
    },
  });
  registerIndicator<Record<string, number>>({
    name: "ST_MACD",
    shortName: "MACD",
    precision: 2,
    figures: [
      {
        key: "histogram",
        title: "MACD: ",
        type: "bar",
        baseValue: 0,
        styles: ({ data }) => ({
          color: (data.current?.histogram ?? 0) >= 0 ? "#be463e" : "#4f8c42",
          style: "fill",
        }),
      },
      {
        key: "dif",
        title: "DIF: ",
        type: "line",
        styles: () => ({ color: colors[0], size: 1 }),
      },
      {
        key: "dea",
        title: "DEA: ",
        type: "line",
        styles: () => ({ color: colors[1], size: 1 }),
      },
    ],
    calc: (data) => {
      const v = macd(asBars(data));
      return data.map((_, i) => ({
        histogram: v.histogram[i],
        dif: v.dif[i],
        dea: v.dea[i],
      }));
    },
  });
  for (const type of ["KDJ", "RSI", "WR", "CCI"] as const) {
    registerIndicator<Record<string, number>>({
      name: `ST_${type}`,
      shortName: type,
      precision: 2,
      figures: lines(
        type === "KDJ"
          ? ["K", "D", "J"]
          : type === "RSI"
            ? ["RSI6", "RSI12"]
            : [type],
      ),
      calc: (data) => resultRows(oscillator(asBars(data), type), data.length),
    });
  }
}
export const stockStyles: DeepPartial<Styles> = {
  grid: {
    horizontal: { color: "#232323", style: "solid" },
    vertical: { color: "#232323", style: "solid" },
  },
  candle: {
    bar: {
      upColor: "#c94840",
      downColor: "#539447",
      noChangeColor: "#929292",
      upBorderColor: "#c94840",
      downBorderColor: "#539447",
      upWickColor: "#c94840",
      downWickColor: "#539447",
    },
    priceMark: {
      high: { show: false },
      low: { show: false },
      last: {
        compareRule: "previous_close",
        upColor: "#b53f38",
        downColor: "#4b8d40",
        text: { size: 10 },
        extendTexts: [],
      },
    },
    tooltip: {
      showRule: "follow_cross",
      showType: "rect",
      title: { size: 11 },
      legend: { size: 11 },
      rect: { color: "#252525", borderColor: "#383838", borderRadius: 6 },
      features: [],
    },
  },
  indicator: {
    tooltip: {
      title: { size: 10, color: "#a0a0a0" },
      legend: { size: 10 },
      features: [],
    },
    lastValueMark: { show: false },
  },
  xAxis: {
    show: true,
    size: 24,
    axisLine: { color: "#2d2d2d" },
    tickLine: { show: false },
    tickText: { color: "#929292", size: 10 },
  },
  yAxis: {
    axisLine: { show: false },
    tickLine: { show: false },
    tickText: { color: "#929292", size: 10 },
  },
  separator: { color: "#2d2d2d", size: 1, activeBackgroundColor: "#ffffff08" },
  crosshair: {
    horizontal: {
      line: { color: "#6d6d6d" },
      text: { backgroundColor: "#424242", size: 10 },
      features: [],
    },
    vertical: {
      line: { color: "#6d6d6d" },
      text: { backgroundColor: "#424242", size: 10 },
    },
  },
  overlay: {
    point: {
      color: "#141414",
      borderColor: "#d7a64a",
      activeColor: "#d7a64a",
      activeBorderColor: "#141414",
      radius: 3,
      activeRadius: 4,
    },
    line: { color: "#d7a64a", size: 1 },
    rect: { color: "#d7a64a14", borderColor: "#d7a64a" },
    polygon: { color: "#d7a64a14", borderColor: "#d7a64a" },
    text: { color: "#d7a64a", size: 11, backgroundColor: "#252525" },
  },
};
