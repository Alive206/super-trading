import type {
  Chart,
  Overlay,
  OverlayCreate,
  OverlayMode,
  OverlayEvent,
} from "klinecharts";
import { createClientId } from '../../../lib/client-id.ts';
import {
  defaultDrawingStyle,
  tools,
  type DrawingRecord,
  type DrawingSnapshot,
  type DrawingStyle,
  type DrawingTool,
  type DrawingPoint,
} from "../drawing-types.ts";
import {
  DrawingHistory,
  readDrawings,
  writeDrawings,
  validRecord,
  type StorageLike,
} from "./drawing-storage.ts";

export class DrawingController {
  private chart: Chart | null = null;
  private history: DrawingHistory;
  private listeners = new Set<() => void>();
  private restoring = false;
  private pendingId: string | null = null;
  private text = "";
  private storage: StorageLike;
  private key: string;
  private snapshot: DrawingSnapshot;
  onEditText: ((id: string, text: string) => void) | null = null;
  setTextEditor(callback: ((id: string, text: string) => void) | null) {
    this.onEditText = callback;
  }

  constructor(storage: StorageLike, key: string) {
    this.storage = storage;
    this.key = key;
    const initial = readDrawings(storage, key);
    this.history = new DrawingHistory(initial.records);
    this.snapshot = {
      records: initial.records,
      activeTool: "cursor",
      selectedId: null,
      style: { ...defaultDrawingStyle },
      mode: "normal",
      hidden: false,
      stayDrawing: false,
      undoCount: 0,
      redoCount: 0,
      storageError: initial.error,
    };
  }
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  getSnapshot = () => this.snapshot;
  private emit(patch: Partial<DrawingSnapshot> = {}) {
    this.snapshot = {
      ...this.snapshot,
      ...patch,
      records: this.history.records,
      undoCount: this.history.past.length,
      redoCount: this.history.future.length,
    };
    this.listeners.forEach((listener) => listener());
  }
  attach(chart: Chart) {
    this.chart = chart;
    this.restore();
  }
  detach() {
    this.cancel();
    this.chart = null;
  }
  private persist() {
    const error = writeDrawings(this.storage, this.key, this.history.records);
    this.emit({ storageError: error });
  }
  private commit(records: DrawingRecord[]) {
    if (this.history.commit(records)) this.persist();
  }
  private serialize(overlay: Overlay): DrawingRecord | null {
    if (!Object.hasOwn(tools, overlay.name)) return null;
    const data = this.chart?.getDataList() ?? [];
    // The engine resolves timestamps for real bars and extrapolates empty-space
    // anchors from the current period. Store those timestamps, never dataIndex.
    const points = overlay.points.map((point) => ({
      timestamp:
        point.timestamp ?? data[point.dataIndex ?? -1]?.timestamp ?? NaN,
      value: point.value ?? NaN,
    }));
    if (
      points.some(
        (p) => !Number.isFinite(p.timestamp) || !Number.isFinite(p.value),
      )
    )
      return null;
    const name = overlay.name as DrawingRecord["name"];
    const record: DrawingRecord = {
      id: overlay.id,
      name,
      points,
      style: {
        color: overlay.styles?.line?.color ?? this.snapshot.style.color,
        width: overlay.styles?.line?.size ?? this.snapshot.style.width,
        dashed: overlay.styles?.line?.style === "dashed",
      },
      lock: overlay.lock,
      visible:
        this.history.records.find((r) => r.id === overlay.id)?.visible ?? true,
      ...(name === "stText" ? { text: String(overlay.extendData ?? "") } : {}),
      ...(this.history.records.find((r) => r.id === overlay.id)?.agentChartId
        ? { agentChartId: this.history.records.find((r) => r.id === overlay.id)!.agentChartId } : {}),
    };
    return validRecord(record) ? record : null;
  }
  private callbacks(): Partial<OverlayCreate> {
    const select = ({ overlay }: OverlayEvent<unknown>) => {
      if (!this.restoring && this.pendingId !== overlay.id)
        this.emit({ selectedId: overlay.id });
    };
    return {
      onSelected: select,
      onClick: select,
      onDoubleClick: (event) => {
        select(event);
        if (event.overlay.name === "stText")
          this.onEditText?.(
            event.overlay.id,
            String(event.overlay.extendData ?? ""),
          );
      },
      onRightClick: (event) => {
        event.preventDefault?.();
        select(event);
      },
      onDeselected: ({ overlay }) => {
        if (!this.restoring && this.snapshot.selectedId === overlay.id)
          this.emit({ selectedId: null });
      },
      onDrawEnd: ({ overlay }) => {
        if (this.restoring) return;
        this.pendingId = null;
        const record = this.serialize(overlay);
        if (!record) {
          this.restoring = true;
          this.chart?.removeOverlay({ id: overlay.id });
          this.restoring = false;
          this.emit({
            activeTool: "cursor",
            selectedId: null,
            storageError: "图形未完成或锚点无效，请重新绘制",
          });
          return;
        }
        this.commit([
          ...this.history.records.filter((r) => r.id !== record.id),
          record,
        ]);
        const repeat = this.snapshot.stayDrawing,
          tool = this.snapshot.activeTool;
        this.emit({
          selectedId: overlay.id,
          activeTool: repeat ? tool : "cursor",
        });
        if (repeat && tool !== "cursor")
          queueMicrotask(() => {
            if (this.chart && this.snapshot.activeTool === tool)
              this.begin(tool, this.text);
          });
      },
      onPressedMoveEnd: ({ overlay }) => {
        if (this.restoring) return;
        const record = this.serialize(overlay);
        if (record)
          this.commit(
            this.history.records.map((r) => (r.id === record.id ? record : r)),
          );
      },
      onRemoved: ({ overlay }) => {
        if (this.restoring || this.pendingId === overlay.id) return;
        this.commit(this.history.records.filter((r) => r.id !== overlay.id));
        if (this.snapshot.selectedId === overlay.id)
          this.emit({ selectedId: null });
      },
    };
  }
  private styles(style: DrawingStyle) {
    return {
      line: {
        color: style.color,
        size: style.width,
        style: style.dashed ? ("dashed" as const) : ("solid" as const),
      },
      text: { color: style.color },
      rect: {
        borderColor: style.color,
        borderSize: style.width,
        borderStyle: style.dashed ? ("dashed" as const) : ("solid" as const),
      },
      polygon: { borderColor: style.color, borderSize: style.width },
      point: { borderColor: style.color, activeColor: style.color },
    };
  }
  private restore() {
    if (!this.chart) return;
    this.restoring = true;
    this.pendingId = null;
    this.chart.removeOverlay();
    this.history.records.forEach((r) =>
      this.chart?.createOverlay({
        name: r.name,
        id: r.id,
        paneId: "candle_pane",
        points: r.points,
        lock: r.lock,
        visible: r.visible && !this.snapshot.hidden,
        mode: this.snapshot.mode,
        styles: this.styles(r.style),
        extendData: r.text,
        ...this.callbacks(),
      }),
    );
    this.restoring = false;
  }
  cancel = () => {
    if (this.pendingId) {
      this.restoring = true;
      this.chart?.removeOverlay({ id: this.pendingId });
      this.restoring = false;
      this.pendingId = null;
    }
    this.emit({ activeTool: "cursor" });
  };
  begin = (tool: DrawingTool, text = "") => {
    this.cancel();
    if (tool === "cursor" || !this.chart) return;
    if (this.history.records.length >= 500) {
      this.emit({
        storageError: "当前图表最多保存 500 个图形，请先删除部分图形",
      });
      return;
    }
    if (this.snapshot.hidden) this.toggleHidden();
    this.text = text;
    const id = createClientId();
    this.pendingId = id;
    this.emit({ activeTool: tool, selectedId: null });
    const result = this.chart.createOverlay({
      name: tool,
      id,
      paneId: "candle_pane",
      mode: this.snapshot.mode,
      modeSensitivity: 8,
      styles: this.styles(this.snapshot.style),
      extendData: text,
      ...this.callbacks(),
    });
    if (!result) {
      this.pendingId = null;
      this.emit({ activeTool: "cursor", storageError: "无法启用绘图工具" });
    }
  };
  applyAnalysis = (chartId: string, drawings: { name: string; points: DrawingPoint[] }[]) => {
    if (!this.chart) throw new Error("图表尚未就绪");
    const timestamps = new Set(this.chart.getDataList().map((bar) => bar.timestamp));
    if (drawings.some((drawing) => drawing.points.some((point) => !timestamps.has(point.timestamp))))
      throw new Error("请先加载绘图锚点对应的历史K线后重试");
    const records: DrawingRecord[] = drawings.map((drawing, index) => ({
      id: `${chartId}-${index}`, name: drawing.name as DrawingRecord["name"],
      points: drawing.points, style: { ...defaultDrawingStyle },
      lock: true, visible: true, agentChartId: chartId,
    }));
    if (!records.every(validRecord)) throw new Error("分析图参数无效");
    const existing = this.history.records.filter((r) => r.agentChartId !== chartId);
    if (existing.length + records.length > 500) throw new Error("图形数量超过上限");
    this.cancel();
    this.commit([...existing, ...records]);
    this.restore();
  };
  changeStyle = (style: Partial<DrawingStyle>) => {
    const merged = { ...this.snapshot.style, ...style };
    this.emit({ style: merged });
    const id = this.snapshot.selectedId;
    if (id) {
      const records = this.history.records.map((r) =>
        r.id === id ? { ...r, style: { ...r.style, ...style } } : r,
      );
      const record = records.find((r) => r.id === id);
      if (record)
        this.chart?.overrideOverlay({
          name: record.name,
          id,
          styles: this.styles(record.style),
        });
      this.commit(records);
    }
    if (this.pendingId)
      this.chart?.overrideOverlay({
        id: this.pendingId,
        styles: this.styles(merged),
      });
  };
  setMode = (mode: OverlayMode) => {
    this.emit({ mode });
    this.chart?.overrideOverlay({ mode });
  };
  toggleStay = () => this.emit({ stayDrawing: !this.snapshot.stayDrawing });
  select = (id: string | null) => {
    this.cancel();
    this.emit({ selectedId: id });
  };
  updateRecord = (
    id: string,
    patch: Partial<Pick<DrawingRecord, "lock" | "visible" | "text">>,
  ) => {
    const records = this.history.records.map((r) =>
      r.id === id ? { ...r, ...patch } : r,
    );
    const record = records.find((r) => r.id === id);
    if (record)
      this.chart?.overrideOverlay({
        id,
        lock: record.lock,
        visible: record.visible && !this.snapshot.hidden,
        extendData: record.text,
      });
    this.commit(records);
  };
  toggleLocks = () => {
    const lock = !this.history.records.every((r) => r.lock);
    this.commit(this.history.records.map((r) => ({ ...r, lock })));
    this.chart?.overrideOverlay({ lock });
  };
  toggleHidden = () => {
    this.cancel();
    const hidden = !this.snapshot.hidden;
    this.emit({ hidden });
    this.history.records.forEach((r) =>
      this.chart?.overrideOverlay({ id: r.id, visible: r.visible && !hidden }),
    );
  };
  remove = (id = this.snapshot.selectedId) => {
    if (!id) return;
    this.restoring = true;
    this.chart?.removeOverlay({ id });
    this.restoring = false;
    this.commit(this.history.records.filter((r) => r.id !== id));
    if (id === this.snapshot.selectedId) this.emit({ selectedId: null });
  };
  clear = () => {
    this.cancel();
    this.commit([]);
    this.restore();
    this.emit({ selectedId: null });
  };
  undo = () => {
    this.cancel();
    if (this.history.undo()) {
      this.restore();
      this.persist();
      this.emit({ selectedId: null });
    }
  };
  redo = () => {
    this.cancel();
    if (this.history.redo()) {
      this.restore();
      this.persist();
      this.emit({ selectedId: null });
    }
  };
  fit = () => {
    if (!this.chart) return;
    const width = this.chart.getSize("candle_pane", "main")?.width ?? 600;
    this.chart.setBarSpace(
      Math.max(
        0.1,
        Math.min(
          12,
          (width - 60) / Math.max(30, this.chart.getDataList().length),
        ),
      ),
    );
    this.chart.setOffsetRightDistance(50);
    this.chart.scrollToRealTime();
  };
  exportImage = () => {
    if (!this.chart) return;
    const a = document.createElement("a");
    a.href = this.chart.getConvertPictureUrl(true, "png", "#141414");
    a.download = `${this.chart.getSymbol()?.ticker ?? "stock"}-chart.png`;
    a.click();
  };
}
