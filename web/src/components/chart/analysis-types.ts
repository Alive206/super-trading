import type { Bar } from "../../api";
import type { DrawingPoint } from "./drawing-types";

export interface AnalysisSeries {
  name: string;
  group: string;
  values: (number | null)[];
  pane: "price" | "oscillator" | "volume";
  kind: "line" | "bar";
}
export interface AnalysisChart {
  id: string;
  symbol: string;
  period: "day";
  adjust: "qfq" | "raw";
  scenario: string;
  thesis: string;
  reason: string;
  indicators: string[];
  bars: Bar[];
  series: AnalysisSeries[];
  drawings: { name: string; points: DrawingPoint[] }[];
  observations: string[];
  missing: string[];
  renderStatus: string;
}
