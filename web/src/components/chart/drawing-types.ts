import type { OverlayMode } from "klinecharts";

export const tools = {
  segment: { label: "趋势线", hint: "依次点击起点和终点", points: 2 },
  rayLine: { label: "射线", hint: "依次点击起点和方向点", points: 2 },
  straightLine: { label: "延长线", hint: "依次点击两点", points: 2 },
  horizontalStraightLine: { label: "水平线", hint: "点击确定价格", points: 1 },
  verticalStraightLine: { label: "垂直线", hint: "点击确定日期", points: 1 },
  priceLine: { label: "价格射线", hint: "点击确定起点和价格", points: 1 },
  parallelStraightLine: {
    label: "平行通道",
    hint: "先确定基线两点，再点击确定通道宽度",
    points: 3,
  },
  priceChannelLine: {
    label: "价格通道",
    hint: "先确定基线两点，再点击确定通道宽度",
    points: 3,
  },
  stFibonacci: {
    label: "斐波那契回撤",
    hint: "依次点击波段起点和终点",
    points: 2,
  },
  stRectangle: { label: "矩形", hint: "依次点击两个对角点", points: 2 },
  stTriangle: { label: "三角形", hint: "依次点击三个顶点", points: 3 },
  stPriceRange: { label: "价格范围", hint: "依次点击起点和终点", points: 2 },
  stDateRange: { label: "日期范围", hint: "依次点击开始和结束日期", points: 2 },
  stRange: { label: "日期和价格范围", hint: "依次点击起点和终点", points: 2 },
  stText: { label: "文字", hint: "点击放置文字，双击可编辑", points: 1 },
  brush: { label: "画笔", hint: "按住鼠标拖动，松开完成", points: 2 },
} as const;
export type ToolName = keyof typeof tools;
export type DrawingTool = ToolName | "cursor";
export interface DrawingStyle {
  color: string;
  width: number;
  dashed: boolean;
}
export interface DrawingPoint {
  timestamp: number;
  value: number;
}
export interface DrawingRecord {
  id: string;
  name: ToolName;
  points: DrawingPoint[];
  style: DrawingStyle;
  lock: boolean;
  visible: boolean;
  text?: string;
  agentChartId?: string;
}
export interface DrawingSnapshot {
  records: DrawingRecord[];
  selectedId: string | null;
  activeTool: DrawingTool;
  style: DrawingStyle;
  mode: OverlayMode;
  stayDrawing: boolean;
  hidden: boolean;
  undoCount: number;
  redoCount: number;
  storageError: string;
}
export const defaultDrawingStyle: DrawingStyle = {
  color: "#d7a64a",
  width: 1,
  dashed: false,
};
export const drawingColors = [
  "#d7a64a",
  "#d6d6d6",
  "#d46861",
  "#71a886",
  "#719bc9",
];
