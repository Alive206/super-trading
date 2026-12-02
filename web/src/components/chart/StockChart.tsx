import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { init, dispose } from "klinecharts";
import type { Bar } from "@/api";
import type { Indicator, Timeframe } from "@/pages/home/type";
import { Button } from "@/components/ui/button";
import { AppDialog } from "@/components/common/AppDialog";
import { Trash2 } from "lucide-react";
import { ChartDrawingToolbar } from "./ChartDrawingToolbar";
import { DrawingProperties } from "./DrawingProperties";
import { DrawingObjectsDialog, DrawingTextDialog } from "./DrawingDialogs";
import { tools, type DrawingTool } from "./drawing-types";
import { DrawingController } from "./lib/drawing-controller";
import { drawingStorageKey } from "./lib/drawing-storage";
import type { AnalysisChart } from "./analysis-types";
import { applyResearchSeries } from "./lib/research-series";
import { reportChartResult } from "@/api";
import { registerDrawings } from "./overlays/register";
import { registerStockIndicators, stockStyles } from "./lib/indicators";
import { chartData, chartPeriod } from "./lib/market-adapter";
import { aggregateBars } from "@/pages/home/lib/indicators";

export function StockChart({
  bars,
  symbol,
  period,
  adjust,
  user,
  indicator,
  overlay,
  hasMore = false,
  loadMore,
  historyBoundary,
  agentChart,
}: {
  bars: Bar[];
  symbol: string;
  period: Timeframe;
  adjust: string;
  user: string;
  indicator: Indicator;
  overlay: "MA" | "BOLL" | "EMA" | "none";
  hasMore?: boolean;
  loadMore?: (before: string) => Promise<{bars: Bar[]; hasMore: boolean; historyStart?: string | null; listingDate?: string | null}>;
  historyBoundary?: {historyStart?: string | null; listingDate?: string | null};
  agentChart?: { artifact: AnalysisChart; runId: number } | null;
}) {
  const root = useRef<HTMLDivElement>(null),
    container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ReturnType<typeof init>>(null);
  const dataRef = useRef(chartData(bars));
  const loaderRef = useRef(loadMore);
  const moreRef = useRef(hasMore);
  const [historyError, setHistoryError] = useState("");
  const [historyEnd, setHistoryEnd] = useState<{start: string | null; listing: string | null} | null>(
    () => !hasMore ? { start: historyBoundary?.historyStart ?? bars[0]?.date ?? null, listing: historyBoundary?.listingDate ?? null } : null,
  );
  const [atHistoryStart, setAtHistoryStart] = useState(false);
  useEffect(() => { loaderRef.current = loadMore; }, [loadMore]);
  useEffect(() => { moreRef.current = hasMore; }, [hasMore]);
  const [controller] = useState(
    () =>
      new DrawingController(
        {
          getItem: (key) => localStorage.getItem(key),
          setItem: (key, value) => localStorage.setItem(key, value),
        },
        drawingStorageKey(user, symbol, adjust, period),
      ),
  );
  const state = useSyncExternalStore(
    controller.subscribe,
    controller.getSnapshot,
  );
  const [clearOpen, setClearOpen] = useState(false),
    [objectsOpen, setObjectsOpen] = useState(false);
  const [textEdit, setTextEdit] = useState<{
    id: string | null;
    text: string;
  } | null>(null);
  const [focused, setFocused] = useState(false);
  const selected = state.records.find((r) => r.id === state.selectedId);
  useEffect(() => {
    if (!agentChart) return;
    const { artifact, runId } = agentChart;
    if (artifact.symbol !== symbol || artifact.period !== period || artifact.adjust !== adjust) return;
    let cancelled = false;
    const apply = async () => {
      try {
        const chart = chartRef.current;
        if (!chart) throw new Error("主图尚未就绪");
        const merged = new Map(dataRef.current.map((bar) => [bar.timestamp, bar]));
        chartData(artifact.bars).forEach((bar) => { if (!merged.has(bar.timestamp)) merged.set(bar.timestamp,bar); });
        dataRef.current = [...merged.values()].sort((a,b)=>a.timestamp-b.timestamp);
        chart.resetData();
        for (let i=0;i<90;i++) {
          await new Promise<void>((resolve)=>requestAnimationFrame(()=>resolve()));
          if (cancelled) return;
          if (chart.getDataList().length !== dataRef.current.length) continue;
          controller.applyAnalysis(artifact.id,artifact.drawings);
          applyResearchSeries(chart,artifact);
          for(let j=0;j<60;j++){
            await new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()));
            if(cancelled)return;
            if(chart.getIndicators().filter(item=>item.name==="ST_AGENT_SERIES").every(
              item=>item.result.length===chart.getDataList().length))break;
            if(j===59)throw new Error("技术指标计算超时");
          }
          container.current?.setAttribute("data-agent-chart",artifact.id);
          container.current?.setAttribute("data-agent-indicators",artifact.indicators.join(","));
          const width=chart.getSize("candle_pane","main")?.width ?? 600;
          chart.setBarSpace(Math.min(40,Math.max(1,(width-40)/artifact.bars.length)));
          chart.scrollToRealTime();
          await new Promise<void>((resolve)=>requestAnimationFrame(()=>resolve()));
          if (cancelled) return;
          await reportChartResult(runId,artifact.id,"applied");
          return;
        }
        throw new Error("主图加载超时");
      } catch (error) {
        if (cancelled) return;
        setHistoryError(error instanceof Error ? error.message : "主图绘制失败");
        await reportChartResult(runId,artifact.id,"failed").catch(()=>undefined);
      }
    };
    const timer=setTimeout(()=>void apply(),0);
    return ()=>{cancelled=true;clearTimeout(timer);};
  }, [agentChart,controller,symbol,period,adjust]);
  useEffect(() => {
    const apply = (event: Event) => {
      const artifact = (event as CustomEvent<AnalysisChart>).detail;
      if (artifact.symbol !== symbol || artifact.period !== period || artifact.adjust !== adjust) {
        window.dispatchEvent(new CustomEvent("st:analysis-applied", { detail: {
          id: artifact.id, message: "请将主图切换至相同标的、日线和复权口径后重试",
        } }));
        return;
      }
      try {
        controller.applyAnalysis(artifact.id, artifact.drawings);
        window.dispatchEvent(new CustomEvent("st:analysis-applied", { detail: {
          id: artifact.id, message: "绘图已应用到主图，可撤销",
        } }));
      } catch (error) {
        const message = error instanceof Error ? error.message : "应用图形失败";
        setHistoryError(message);
        window.dispatchEvent(new CustomEvent("st:analysis-applied", { detail: { id: artifact.id, message } }));
      }
    };
    window.addEventListener("st:apply-analysis", apply);
    return () => window.removeEventListener("st:apply-analysis", apply);
  }, [controller, symbol, period, adjust]);

  useEffect(() => {
    if (!container.current) return;
    registerDrawings();
    registerStockIndicators();
    const chart = init(container.current, {
      locale: "zh-CN",
      timezone: "Asia/Shanghai",
      styles: stockStyles,
      hotkey: { enabled: false },
      layout: {
        barSpaceLimit: { min: 0.1, max: 50 },
        yAxis: {
          position: "left",
          inside: false,
          gap: { top: 0.12, bottom: 0.1 },
        },
      },
    });
    if (!chart) return;
    chartRef.current = chart;
    if (!moreRef.current) chart.setMaxOffsetLeftDistance(0);
    chart.setSymbol({ ticker: symbol, pricePrecision: 2, volumePrecision: 0 });
    chart.setPeriod(chartPeriod(period));
    chart.setDataLoader({
      getBars: async ({ type, timestamp, callback }) => {
        if (type === "init") { callback(dataRef.current, {forward: moreRef.current, backward:false}); return; }
        if (type !== "forward" || !loaderRef.current || !moreRef.current) { callback([], false); return; }
        const earliest = timestamp ?? dataRef.current[0]?.timestamp;
        if (earliest == null) { callback([], false); return; }
        try {
          setHistoryError("");
          const before = new Date(earliest + 8*3600_000).toISOString().slice(0,10);
          const result = await loaderRef.current(before);
          const older = chartData(aggregateBars(result.bars, period)).filter(bar => bar.timestamp < earliest);
          if (chartRef.current !== chart) return;
          moreRef.current = result.hasMore;
          if (!result.hasMore) chart.setMaxOffsetLeftDistance(0);
          dataRef.current = [...older, ...dataRef.current];
          if (!result.hasMore) setHistoryEnd({
            start: result.historyStart ?? (dataRef.current[0] ? new Date(dataRef.current[0].timestamp + 8*3600_000).toISOString().slice(0,10) : null),
            listing: result.listingDate ?? null,
          });
          callback(older, {forward: result.hasMore, backward:false});
          // Apply the engine's native boundary to an already overscrolled viewport as
          // soon as the final page arrives. Native limits also cover wheel/zoom/fling.
          if (!result.hasMore) chart.scrollByDistance(0);
        } catch (error) {
          if (chartRef.current !== chart) return;
          setHistoryError(error instanceof Error ? error.message : "历史数据加载失败");
          callback([], {forward:false, backward:false});
        }
      },
    });
    const boundaryChange = () => setAtHistoryStart(chart.getVisibleRange().from === 0);
    chart.subscribeAction("onVisibleRangeChange", boundaryChange);
    chart.createIndicator({ name: "ST_VOLUME", paneId: "volume_pane" });
    for (const paneId of ["candle_pane", "volume_pane"]) {
      chart.createIndicator({ name: "ST_TIME_AXIS", paneId }, true);
      chart.getYAxes({ paneId }).forEach((axis) => axis.override({ gap: { bottom: 30 } }));
    }
    controller.attach(chart);
    let previousHeight = 0;
    const resize = () => {
      chart.resize();
      const height = container.current?.clientHeight ?? 600;
      if (Math.abs(height - previousHeight) > 15) {
        chart.setPaneOptions({
          id: "volume_pane",
          height: Math.max(65, Math.round(height * 0.21)),
          minHeight: 45,
          dragEnabled: true,
        });
        chart.setPaneOptions({
          id: "oscillator_pane",
          height: Math.max(75, Math.round(height * 0.23)),
          minHeight: 45,
          dragEnabled: true,
        });
        previousHeight = height;
      }
    };
    const observer = new ResizeObserver(resize);
    observer.observe(container.current);
    const frame = requestAnimationFrame(() => {
      resize();
      chart.setBarSpace(8);
      chart.setOffsetRightDistance(50);
      chart.scrollToRealTime();
    });
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      chart.unsubscribeAction("onVisibleRangeChange", boundaryChange);
      controller.detach();
      chartRef.current = null;
      dispose(chart);
    };
  }, [controller, symbol, period]);

  useEffect(() => {
    const chart = chartRef.current,
      previous = dataRef.current;
    const range = chart?.getVisibleRange();
    const anchorIndex = Math.max(
      0,
      Math.min(previous.length - 1, Math.floor(range?.from ?? 0)),
    );
    const anchorTime = previous[anchorIndex]?.timestamp;
    const merged = new Map(previous.map(bar => [bar.timestamp, bar]));
    chartData(bars).forEach(bar => merged.set(bar.timestamp,bar));
    dataRef.current = [...merged.values()].sort((a,b)=>a.timestamp-b.timestamp);
    chart?.resetData();
    // Refreshing a historical view should not jump to the latest candle.
    if (chart && range && range.realTo < previous.length - 1) {
      const nextAnchor = dataRef.current.findIndex(
        (bar) => bar.timestamp === anchorTime,
      );
      if (nextAnchor >= 0)
        chart.scrollByDistance(
          (range.realTo +
            nextAnchor -
            anchorIndex -
            chart.getVisibleRange().realTo) *
            chart.getBarSpace().bar,
        );
    }
  }, [bars]);
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    ["MA", "EMA", "BOLL"].forEach((name) =>
      chart.removeIndicator({ name: `ST_${name}`, paneId: "candle_pane" }),
    );
    if (overlay !== "none")
      chart.createIndicator(
        {
          name: `ST_${overlay}`,
          paneId: "candle_pane",
          styles: { tooltip: { showRule: "none" } },
        },
        true,
      );
  }, [overlay]);
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const old = chart.getIndicators({ paneId: "oscillator_pane" });
    // Create the replacement first so the pane height and scale settings survive.
    chart.createIndicator(
      { name: `ST_${indicator}`, paneId: "oscillator_pane" },
      true,
    );
    old.forEach((item) => chart.removeIndicator({ id: item.id }));
    chart.setPaneOptions({
      id: "oscillator_pane",
      height: Math.max(
        75,
        Math.round((container.current?.clientHeight ?? 500) * 0.23),
      ),
      minHeight: 45,
      dragEnabled: true,
    });
  }, [indicator]);
  useEffect(() => {
    controller.setTextEditor((id, text) => setTextEdit({ id, text }));
    return () => {
      controller.setTextEditor(null);
    };
  }, [controller]);
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (
        target.closest(
          'input,textarea,select,[contenteditable="true"],[role="dialog"],[role="menu"],[role="listbox"]',
        )
      )
        return;
      if (!root.current?.contains(target) && !focused) return;
      if (
        document.querySelector('[role="dialog"],[role="menu"],[role="listbox"]')
      )
        return;
      const command = event.ctrlKey || event.metaKey;
      if (event.key === "Escape") {
        const current = controller.getSnapshot();
        if (current.activeTool === "cursor" && !current.selectedId) return;
        event.preventDefault();
        event.stopPropagation();
        controller.cancel();
        controller.select(null);
      } else if (command && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) controller.redo();
        else controller.undo();
      } else if (command && event.key.toLowerCase() === "y") {
        event.preventDefault();
        controller.redo();
      } else if (
        ["Delete", "Backspace"].includes(event.key) &&
        controller.getSnapshot().selectedId
      ) {
        event.preventDefault();
        controller.remove();
      }
    };
    document.addEventListener("keydown", keydown, true);
    return () => document.removeEventListener("keydown", keydown, true);
  }, [controller, focused]);
  const choose = (tool: DrawingTool) => {
    if (tool === "cursor") controller.select(null);
    else if (tool === "stText") {
      controller.cancel();
      setTextEdit({ id: null, text: "" });
    } else controller.begin(tool);
    setFocused(true);
  };
  return (
    <section
      ref={root}
      className="stock-chart"
      aria-label="股票绘图工作区"
      tabIndex={0}
      data-drawing-count={state.records.length}
      data-active-tool={state.activeTool}
      onPointerDown={() => setFocused(true)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget))
          setFocused(false);
      }}
    >
      <ChartDrawingToolbar
        state={state}
        controller={controller}
        choose={choose}
        onClear={() => setClearOpen(true)}
        onObjects={() => setObjectsOpen(true)}
      />
      <div className="stock-chart-main">
        {historyEnd && atHistoryStart && !historyError && <div className="history-boundary" role="status">
          {historyEnd.listing && historyEnd.start === historyEnd.listing
            ? `已到上市首日 · ${historyEnd.listing}`
            : `已到历史起点${historyEnd.start ? ` · 数据源最早记录 ${historyEnd.start}` : ""}`}
          {historyEnd.listing && historyEnd.start !== historyEnd.listing && <span>上市日期 {historyEnd.listing}</span>}
        </div>}
        <div
          ref={container}
          className="stock-chart-canvas"
          aria-label="K线、成交量与技术指标图"
          onContextMenu={(e) => e.preventDefault()}
        />
        {(selected || state.activeTool !== "cursor") && (
          <DrawingProperties
            state={state}
            controller={controller}
            editText={(id, text) => setTextEdit({ id, text })}
          />
        )}
        <div className="drawing-status" role="status">
          {historyError ? <button type="button" className="history-retry" onClick={() => {
            setHistoryError(""); chartRef.current?.resetData();
          }}>{historyError} · 重试</button> : state.storageError ? (
            <span className="error">{state.storageError}</span>
          ) : state.activeTool !== "cursor" ? (
            <span>
              {tools[state.activeTool].label} · {tools[state.activeTool].hint} ·
              Esc 取消
            </span>
          ) : selected ? (
            <span>
              {tools[selected.name].label} ·{" "}
              {selected.lock ? "已锁定" : "拖动图形或锚点调整"} · Delete 删除
            </span>
          ) : (
            <span>
              {state.records.length
                ? `${state.records.length} 个图形 · 本机保存`
                : ""}
            </span>
          )}
        </div>
      </div>
      {objectsOpen && (
        <DrawingObjectsDialog
          state={state}
          controller={controller}
          onClose={() => setObjectsOpen(false)}
        />
      )}
      {textEdit && (
        <DrawingTextDialog
          initial={textEdit.text}
          onClose={() => setTextEdit(null)}
          onSave={(text) => {
            if (textEdit.id) controller.updateRecord(textEdit.id, { text });
            else controller.begin("stText", text);
            setTextEdit(null);
          }}
        />
      )}
      <AppDialog
        open={clearOpen}
        onOpenChange={setClearOpen}
        title="删除全部图形"
        icon={<Trash2 />}
        description={`删除当前股票、周期和复权方式下的 ${state.records.length} 个图形？可通过撤销恢复。`}
        footer={
          <>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setClearOpen(false)}
            >
              取消
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={() => {
                controller.clear();
                setClearOpen(false);
              }}
            >
              全部删除
            </Button>
          </>
        }
      >
        <span className="sr-only">只影响当前图表</span>
      </AppDialog>
    </section>
  );
}
