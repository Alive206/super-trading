import { useEffect, useRef, useState } from "react";
import { dispose, init, registerIndicator } from "klinecharts";
import { Button } from "@/components/ui/button";
import { AppDialog } from "@/components/common/AppDialog";
import { reportChartResult } from "@/api";
import { chartData } from "./lib/market-adapter";
import { stockStyles } from "./lib/indicators";
import { registerDrawings } from "./overlays/register";
import type { AnalysisChart as ChartArtifact } from "./analysis-types";

const indicatorName = "ST_RESEARCH_SERIES";
let registered = false;
const colors = ["#d7a64a", "#719bc9", "#71a886", "#d46861"];

function registerResearch() {
  if (registered) return;
  registerIndicator<Record<string, number>, number[], Record<string, number>[]>({
    name: indicatorName,
    shortName: "",
    figures: [],
    calc: (_data, indicator) => indicator.extendData ?? [],
  });
  registered = true;
}

export function AnalysisChart({ artifact, runId, live = false, enlarged = false }: {
  artifact: ChartArtifact; runId: number; live?: boolean; enlarged?: boolean;
}) {
  const container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ReturnType<typeof init>>(null);
  const [error, setError] = useState("");
  const [applyStatus, setApplyStatus] = useState("");
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    const applied = (event: Event) => {
      const detail = (event as CustomEvent<{ id: string; message: string }>).detail;
      if (detail.id === artifact.id) setApplyStatus(detail.message);
    };
    window.addEventListener("st:analysis-applied", applied);
    return () => window.removeEventListener("st:analysis-applied", applied);
  }, [artifact.id]);
  useEffect(() => {
    if (!container.current) return;
    registerResearch(); registerDrawings();
    const chart = init(container.current, {
      locale: "zh-CN", timezone: "Asia/Shanghai", styles: stockStyles,
      hotkey: { enabled: false },
    });
    if (!chart) return;
    chartRef.current = chart;
    let disposed = false;
    let observer: ResizeObserver | null = null;
    const acknowledge = (status: "rendered" | "failed") => {
      if (live) void reportChartResult(runId, artifact.id, status).catch(() => undefined);
    };
    try {
      chart.setSymbol({ ticker: artifact.symbol, pricePrecision: 4, volumePrecision: 0 });
      chart.setPeriod({ type: "day", span: 1 });
      const data = chartData(artifact.bars);
      chart.setDataLoader({ getBars: ({ type, callback }) => callback(type === "init" ? data : [], false) });
      const groups = new Map<string, typeof artifact.series>();
      artifact.series.forEach((line) => {
        const group = line.pane === "price" ? "price" : line.group;
        groups.set(group, [...(groups.get(group) ?? []), line]);
      });
      groups.forEach((lines, group) => {
        const paneId = group === "price" ? "candle_pane" : `research_${group}`;
        const id = chart.createIndicator({
          name: indicatorName, shortName: group === "price" ? "" : group,
          paneId, precision: 4, series: group === "price" ? "price" : "normal",
          figures: lines.map((line, i) => ({
            key: `v${i}`, title: `${line.name}: `, type: line.kind,
            baseValue: 0,
            styles: () => ({ color: colors[i % colors.length], size: 1, style: "fill" }),
          })),
          extendData: data.map((_, i) => Object.fromEntries(lines.flatMap((line, j) =>
            line.values[i] == null ? [] : [[`v${j}`, line.values[i]]]))),
          ...(group === "price" ? { createTooltipDataSource: () => ({
            name: "", calcParamsText: "", features: [], legends: [],
          }) } : {}),
        }, true);
        if (!id) throw new Error("指标渲染失败");
        if (group !== "price") chart.setPaneOptions({ id: paneId, height: 80, minHeight: 50 });
      });
      artifact.drawings.forEach((drawing, i) => {
        const id = chart.createOverlay({ name: drawing.name, points: drawing.points,
          id: `${artifact.id}-${i}`, paneId: "candle_pane", lock: true,
          styles: { line: { color: "#d7a64a", size: 1 } } });
        if (!id) throw new Error("图形渲染失败");
      });
      const resize = () => { chart.resize(); };
      observer = new ResizeObserver(resize); observer.observe(container.current);
      // Wait for indicator calculations and browser painting before acknowledging.
      void (async () => {
        for (let i = 0; i < 60; i++) {
          await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
          if (disposed) return;
          if (chart.getDataList().length !== data.length ||
              chart.getIndicators().some((item) => item.result.length !== data.length)) continue;
          chart.resize();
          const width = chart.getSize("candle_pane", "main")?.width ?? 400;
          chart.setBarSpace(Math.max(1, Math.min(50, (width-25)/Math.max(data.length, 1))));
          chart.setOffsetRightDistance(20); chart.scrollToRealTime();
          await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
          if (!disposed) acknowledge("rendered");
          return;
        }
        if (!disposed) acknowledge("failed");
      })();
    } catch {
      queueMicrotask(() => { if (!disposed) setError("分析图渲染失败，可查看下方计算结果"); });
      acknowledge("failed");
    }
    return () => { disposed = true; observer?.disconnect(); chartRef.current = null; dispose(chart); };
  }, [artifact, runId, live]);
  const panes = new Set(artifact.series.filter((s) => s.pane !== "price").map((s) => s.group)).size;
  return <figure className="analysis-chart my-3 min-w-0 border border-border rounded-md p-2">
    <figcaption className="text-xs mb-2">
      <strong>{artifact.symbol} · {artifact.scenario}</strong>
      <div className="text-muted-foreground">日线 · {artifact.adjust === "qfq" ? "前复权" : "不复权"} · {artifact.bars[0]?.date} — {artifact.bars.at(-1)?.date}</div>
      <div>{artifact.indicators.join(" / ")}</div>
    </figcaption>
    <div ref={container} style={{ height: 240+panes*80, width: "100%" }} aria-label={`${artifact.symbol}技术分析图`} />
    {error && <p role="alert" className="error">{error}</p>}
    <p className="text-xs">待检验论点：{artifact.thesis}</p>
    <p className="text-xs text-muted-foreground">选择依据：{artifact.reason}</p>
    <details className="text-xs"><summary>指标与绘图结果 · {artifact.id}</summary>
      <ul>{artifact.observations.map((text, i) => <li key={i}>{text}</li>)}</ul>
      {artifact.missing.length > 0 && <p>数据不足：{artifact.missing.join("；")}</p>}
    </details>
    <Button variant="ghost" size="sm" onClick={() => {
      const chart = chartRef.current;
      if (!chart) return;
      const link = document.createElement("a");
      link.href = chart.getConvertPictureUrl(true, "png", "#141414");
      link.download = `${artifact.symbol}-${artifact.id}.png`; link.click();
    }}>导出分析图</Button>
    {!enlarged && <Button variant="ghost" size="sm" onClick={() => setExpanded(true)}>放大分析图</Button>}
    <Button variant="ghost" size="sm" onClick={() => {
      setApplyStatus("请打开相同标的、日线和复权口径的主图后应用");
      window.dispatchEvent(new CustomEvent("st:apply-analysis", { detail: artifact }));
    }}>应用绘图到主图</Button>
    {applyStatus && <p role="status" className="text-xs text-muted-foreground">{applyStatus}</p>}
    {!enlarged && <AppDialog open={expanded} onOpenChange={setExpanded} title={`${artifact.symbol} · ${artifact.scenario}`}
      className="analysis-chart-dialog">
      {expanded && <AnalysisChart artifact={artifact} runId={runId} enlarged />}
    </AppDialog>}
  </figure>;
}
