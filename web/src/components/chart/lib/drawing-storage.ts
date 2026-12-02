import {
  tools,
  type DrawingRecord,
  type DrawingStyle,
} from "../drawing-types.ts";

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}
export function drawingStorageKey(
  user: string,
  symbol: string,
  adjust: string,
  period: string,
) {
  return `st:drawings:v1:${[user, symbol, adjust, period].map(encodeURIComponent).join(":")}`;
}
export function validStyle(value: unknown): value is DrawingStyle {
  if (!value || typeof value !== "object") return false;
  const s = value as DrawingStyle;
  return (
    /^#[0-9a-f]{6}$/i.test(s.color) &&
    [1, 2, 3, 4].includes(s.width) &&
    typeof s.dashed === "boolean"
  );
}
export function validRecord(value: unknown): value is DrawingRecord {
  if (!value || typeof value !== "object") return false;
  const r = value as DrawingRecord;
  return (
    typeof r.id === "string" &&
    r.id.length < 100 &&
    Object.hasOwn(tools, r.name) &&
    Array.isArray(r.points) &&
    r.points.length >= tools[r.name].points &&
    r.points.length <= 10000 &&
    r.points.every(
      (p) =>
        Number.isFinite(p.timestamp) &&
        p.timestamp > 0 &&
        Number.isFinite(p.value),
    ) &&
    validStyle(r.style) &&
    typeof r.lock === "boolean" &&
    typeof r.visible === "boolean" &&
    (r.agentChartId === undefined ||
      (typeof r.agentChartId === "string" && /^chart-[A-Za-z0-9-]+$/.test(r.agentChartId))) &&
    (r.text === undefined ||
      (typeof r.text === "string" && r.text.length <= 200))
  );
}
export function readDrawings(
  storage: StorageLike,
  key: string,
): { records: DrawingRecord[]; error: string } {
  try {
    const raw = storage.getItem(key);
    if (!raw) return { records: [], error: "" };
    const data = JSON.parse(raw);
    if (
      data.schemaVersion !== 1 ||
      !Array.isArray(data.records) ||
      data.records.length > 500 ||
      !data.records.every(validRecord) ||
      new Set(data.records.map((r: DrawingRecord) => r.id)).size !==
        data.records.length
    ) {
      return { records: [], error: "本地画线数据无法读取，已保留原记录" };
    }
    return { records: data.records, error: "" };
  } catch {
    return { records: [], error: "本地画线存储不可用" };
  }
}
export function writeDrawings(
  storage: StorageLike,
  key: string,
  records: DrawingRecord[],
) {
  try {
    storage.setItem(key, JSON.stringify({ schemaVersion: 1, records }));
    return "";
  } catch {
    return "画线尚未保存，本地存储空间不足或不可用";
  }
}

// Each committed edit is one undo step, including an entire anchor drag.
export class DrawingHistory {
  records: DrawingRecord[];
  past: DrawingRecord[][] = [];
  future: DrawingRecord[][] = [];
  constructor(records: DrawingRecord[]) {
    this.records = structuredClone(records);
  }
  commit(records: DrawingRecord[]) {
    if (JSON.stringify(this.records) === JSON.stringify(records)) return false;
    this.past = [...this.past.slice(-79), this.records];
    this.records = structuredClone(records);
    this.future = [];
    return true;
  }
  undo() {
    const previous = this.past.pop();
    if (!previous) return false;
    this.future.push(this.records);
    this.records = previous;
    return true;
  }
  redo() {
    const next = this.future.pop();
    if (!next) return false;
    this.past.push(this.records);
    this.records = next;
    return true;
  }
}
