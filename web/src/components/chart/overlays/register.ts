import {
  registerOverlay,
  type OverlayFigure,
  type OverlayTemplate,
} from "klinecharts";
import { fibonacciLevels, rangeMeasurement } from "../lib/drawing-math";

let registered = false;
const base = {
  totalStep: 3,
  needDefaultPointFigure: true,
  needDefaultXAxisFigure: true,
  needDefaultYAxisFigure: true,
};
const fibColors = [
  "#919191",
  "#ce6c63",
  "#c4994f",
  "#8aa06a",
  "#60a08d",
  "#6a9eae",
  "#919191",
  "#7c93c1",
];

export function registerDrawings() {
  if (registered) return;
  registered = true;
  registerOverlay({
    ...base,
    name: "stFibonacci",
    createPointFigures: ({ coordinates: c, overlay, yAxis }) => {
      if (c.length < 2 || !yAxis) return [];
      const levels = fibonacciLevels(
        overlay.points[0].value ?? 0,
        overlay.points[1].value ?? 0,
      );
      const left = Math.min(c[0].x, c[1].x),
        right = Math.max(c[0].x, c[1].x);
      const figures: OverlayFigure[] = [];
      levels.forEach(({ ratio, value }, index) => {
        const y = yAxis.convertToPixel(value),
          color =
            overlay.styles?.line?.color &&
            overlay.styles.line.color !== "#d7a64a"
              ? overlay.styles.line.color
              : fibColors[index];
        if (index) {
          const previousY = yAxis.convertToPixel(levels[index - 1].value);
          figures.push({
            type: "rect",
            attrs: {
              x: left,
              y: Math.min(y, previousY),
              width: right - left,
              height: Math.abs(y - previousY),
            },
            styles: { style: "fill", color: `${color}12` },
            ignoreEvent: true,
          });
        }
        figures.push({
          type: "line",
          attrs: {
            coordinates: [
              { x: left, y },
              { x: right, y },
            ],
          },
          styles: { color },
        });
        figures.push({
          type: "text",
          attrs: {
            x: left + 5,
            y: y - 3,
            text: `${ratio} (${value.toFixed(2)})`,
            baseline: "bottom",
          },
          styles: { color, size: 10, backgroundColor: "transparent" },
          ignoreEvent: true,
        });
      });
      figures.push({
        type: "line",
        attrs: { coordinates: c.slice(0, 2) },
        styles: { style: "dashed", color: "#999999", size: 1 },
      });
      return figures;
    },
  });
  registerOverlay({
    ...base,
    name: "stRectangle",
    createPointFigures: ({ coordinates: c, overlay }) =>
      c.length < 2
        ? []
        : [
            {
              type: "rect",
              attrs: {
                x: Math.min(c[0].x, c[1].x),
                y: Math.min(c[0].y, c[1].y),
                width: Math.abs(c[0].x - c[1].x),
                height: Math.abs(c[0].y - c[1].y),
              },
              styles: {
                style: "stroke_fill",
                color: `${overlay.styles?.line?.color ?? "#d7a64a"}12`,
              },
            },
          ],
  });
  registerOverlay({
    ...base,
    name: "stTriangle",
    totalStep: 4,
    createPointFigures: ({ coordinates, overlay }) =>
      coordinates.length < 2
        ? []
        : [
            {
              type: "polygon",
              attrs: { coordinates },
              styles: {
                style: "stroke_fill",
                color: `${overlay.styles?.line?.color ?? "#d7a64a"}12`,
              },
            },
          ],
  });
  for (const name of ["stPriceRange", "stDateRange", "stRange"]) {
    const template: OverlayTemplate = {
      ...base,
      name,
      createPointFigures: ({ chart, coordinates: c, overlay }) => {
        if (c.length < 2) return [];
        const { delta, percent, bars, days } = rangeMeasurement(
          overlay.points[0],
          overlay.points[1],
          chart.getDataList().map((bar) => bar.timestamp),
        );
        const priceText = `${delta >= 0 ? "+" : ""}${delta.toFixed(2)} (${percent === null ? "—" : `${percent >= 0 ? "+" : ""}${percent.toFixed(2)}%`})`;
        const dateText = `${bars ?? "—"} 根K线 · ${days ?? "—"} 自然日`;
        const label =
          name === "stPriceRange"
            ? priceText
            : name === "stDateRange"
              ? dateText
              : `${priceText} · ${dateText}`;
        const x = Math.min(c[0].x, c[1].x),
          y = Math.min(c[0].y, c[1].y);
        const color = overlay.styles?.line?.color ?? "#d7a64a";
        return [
          {
            type: "rect",
            attrs: {
              x,
              y,
              width: Math.max(2, Math.abs(c[1].x - c[0].x)),
              height: Math.max(2, Math.abs(c[1].y - c[0].y)),
            },
            styles: { style: "stroke_fill", color: `${color}14` },
          },
          {
            type: "line",
            attrs: { coordinates: c.slice(0, 2) },
            styles: { style: "dashed" },
          },
          {
            type: "text",
            attrs: {
              x: x + 5,
              y: Math.max(16, y - 5),
              text: label,
              baseline: "bottom",
            },
            styles: {
              color,
              backgroundColor: "#242424",
              size: 11,
              paddingLeft: 5,
              paddingRight: 5,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
            },
            ignoreEvent: true,
          },
        ];
      },
    };
    registerOverlay(template);
  }
  registerOverlay({
    ...base,
    name: "stText",
    totalStep: 2,
    createPointFigures: ({ coordinates, overlay }) =>
      coordinates.length
        ? [
            {
              type: "text",
              attrs: {
                x: coordinates[0].x,
                y: coordinates[0].y,
                text: String(overlay.extendData ?? "标注"),
                baseline: "bottom",
              },
              styles: { size: 13, backgroundColor: "transparent" },
            },
          ]
        : [],
  });
}
