import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  Expand,
  Settings,
  RefreshCw,
  Minimize,
  Download,
  ChevronDown,
  PanelLeftOpen,
  Sparkles,
} from "lucide-react";
import { IconButton } from "@/components/common/IconButton";
import { AppSelect } from "@/components/common/AppSelect";
import { AppMenu } from "@/components/common/AppMenu";
import { AppDialog } from "@/components/common/AppDialog";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { MarketState } from "../hooks/useMarket";
import type { Indicator, Timeframe } from "../type";
import { aggregateBars, overlayValues, number } from "../lib/indicators";
import { loadSession } from "@/api";
import { reportChartResult } from "@/api";
import type { AnalysisChart } from "@/components/chart/analysis-types";
import { QuoteHeader } from "./QuoteHeader";
import { useLiveMarket } from "../hooks/useLiveMarket";
import { IntradayChart } from "./IntradayChart";
import { OrderBook } from "./OrderBook";
const StockChart = lazy(() =>
  import("@/components/chart/StockChart").then((module) => ({
    default: module.StockChart,
  })),
);

export function ChartWorkspace({
  market,
  stocksHidden,
  chatHidden,
  onShowStocks,
  onShowChat,
}: {
  market: MarketState;
  stocksHidden: boolean;
  chatHidden: boolean;
  onShowStocks: () => void;
  onShowChat: () => void;
}) {
  const [view, setView] = useState<Timeframe | "intraday" | "fiveDays">("day");
  const period: Timeframe = view === "intraday" || view === "fiveDays" ? "day" : view;
  const isIntraday = view === "intraday" || view === "fiveDays";
  const live = useLiveMarket(market.selected?.symbol ?? null, view === "fiveDays");
  const setPeriod = setView;
  const [candleOverlay, setCandleOverlay] = useState<"MA" | "BOLL" | "EMA" | "none">("MA");
  const [intradayOverlay, setIntradayOverlay] = useState<"MA" | "BOLL" | "EMA" | "none">("none");
  const overlay = isIntraday ? intradayOverlay : candleOverlay;
  const setOverlay = isIntraday ? setIntradayOverlay : setCandleOverlay;
  const [indicator, setIndicator] = useState<Indicator>("MACD");
  const [settings, setSettings] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [agentChart,setAgentChart]=useState<{artifact:AnalysisChart;runId:number}|null>(null);
  const selectedSymbol=market.selected?.symbol;
  const setMarketAdjust=market.setAdjust;
  useEffect(()=>{
    const receive=(event:Event)=>{
      const command=(event as CustomEvent<{artifact:AnalysisChart;runId:number}>).detail;
      if(command.artifact.symbol!==selectedSymbol){
        void reportChartResult(command.runId,command.artifact.id,"failed").catch(()=>undefined);
        return;
      }
      setView("day");
      setMarketAdjust(command.artifact.adjust);
      setAgentChart(command);
    };
    window.addEventListener("st:agent-chart",receive);
    return ()=>window.removeEventListener("st:agent-chart",receive);
  },[selectedSymbol,setMarketAdjust]);
  useEffect(() => {
    if (!expanded) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [expanded]);
  const bars = useMemo(
    () => {
      const values = [...market.bars];
      const quote = live.quote;
      const date = live.data?.date;
      // Unadjusted live prices must never be mixed with adjusted historical candles.
      if (market.actualAdjust === "raw" && quote?.price && date &&
          market.barsScope === `${market.selected?.symbol}:${market.adjust}`) {
        const index = values.findIndex((bar) => bar.date === date);
        const existing = values[index];
        const candle = { date, open: quote.open ?? existing?.open ?? quote.price,
          high: quote.high ?? existing?.high ?? quote.price, low: quote.low ?? existing?.low ?? quote.price,
          close: quote.price, volume: quote.volume ?? existing?.volume ?? 0,
          amount: quote.amount ?? existing?.amount ?? 0 };
        if (index >= 0) values[index] = candle;
        else if (values.length && date > values[values.length - 1].date) values.push(candle);
      }
      return aggregateBars(values, period);
    },
    [market.bars, period, market.actualAdjust, market.barsScope, market.selected?.symbol, market.adjust, live.quote, live.data?.date],
  );
  const averages = useMemo(
    () =>
      overlayValues(
        bars.map((b) => b.close),
        overlay,
      ),
    [bars, overlay],
  );
  function download() {
    const blob = new Blob(
      [
        "date,open,high,low,close,volume,amount\n" +
          bars
            .map((b) =>
              [b.date, b.open, b.high, b.low, b.close, b.volume, b.amount].join(
                ",",
              ),
            )
            .join("\n"),
      ],
      { type: "text/csv;charset=utf-8" },
    );
    const url = URL.createObjectURL(blob),
      a = document.createElement("a");
    a.href = url;
    a.download = `${market.selected?.symbol ?? "stock"}-${period}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }
  return (
    <main
      className={cn(
        "chart-workspace flex min-h-0 min-w-0 flex-1 flex-col",
        expanded && "chart-expanded",
      )}
    >
      <QuoteHeader stock={market.selected} bars={market.barsScope === `${market.selected?.symbol}:${market.adjust}` ? market.bars : []} quote={live.quote} />
      <div className="chart-periods flex shrink-0 items-center gap-1">
        {stocksHidden && (
          <IconButton
            label="显示股票列表"
            aria-controls="stock-list-panel"
            aria-expanded={false}
            onClick={() => {
              setExpanded(false);
              onShowStocks();
            }}
          >
            <PanelLeftOpen />
          </IconButton>
        )}
        {(
          [
            ["intraday", "分时"],
            ["fiveDays", "五日"],
            ["day", "日K"],
            ["week", "周K"],
            ["month", "月K"],
            ["quarter", "季K"],
            ["year", "年K"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            className={cn("text-tab", view === value && "active")}
            onClick={() => setPeriod(value)}
            aria-pressed={view === value}
          >
            {label}
          </button>
        ))}
        <AppMenu
          label="更多周期"
          trigger={
            <button className="text-tab more-periods" aria-label="更多周期">
              <span>更多</span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>
          }
          items={[
            { label: "日线", onSelect: () => setPeriod("day") },
            { label: "周线", onSelect: () => setPeriod("week") },
            { label: "月线", onSelect: () => setPeriod("month") },
          ]}
        />
        <span className="ml-auto" />
        <AppSelect
          label="复权方式"
          value={isIntraday ? "raw" : market.adjust}
          disabled={isIntraday}
          onChange={market.setAdjust}
          options={[
            { value: "qfq", label: "前复权" },
            { value: "raw", label: "不复权" },
          ]}
        />
        <IconButton
          label={expanded ? "退出全屏图表" : "全屏图表"}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <Minimize /> : <Expand />}
        </IconButton>
        <IconButton label="图表设置" onClick={() => setSettings(true)}>
          <Settings />
        </IconButton>
      </div>
      {!isIntraday && <div className="chart-legend flex items-center gap-4">
        <span>{overlay === "none" ? "K线" : overlay}</span>
        {averages.map((series) => (
          <span key={series.name} style={{ color: series.color }}>
            {series.name}: {number(series.values.at(-1) ?? undefined)}
          </span>
        ))}
      </div>}
      <div className="relative min-h-0 flex-1">
        {!market.selected ? <div className="chart-state">从左侧选择股票</div> : isIntraday ? (
          <div className="intraday-layout"><div className="intraday-plot">{live.points.length ? <>
            <IntradayChart key={`${market.selected.symbol}:${view}`} points={live.points} fiveDays={view === "fiveDays"}
              previousClose={live.quote?.previousClose ?? null} overlay={overlay} indicator={indicator} />
            {live.error && <button className="chart-loading-overlay" onClick={live.retry}>{live.error} · 重试</button>}
          </> : <div className="chart-state">{live.error || "加载分时行情…"}{live.error && <button onClick={live.retry}>重试</button>}</div>}</div><OrderBook quote={live.quote} /></div>
        ) : bars.length > 0 &&
        market.barsScope === `${market.selected.symbol}:${market.adjust}` ? (
          <Suspense fallback={<div className="chart-state">加载图表…</div>}>
            <StockChart
              agentChart={agentChart}
              key={`${market.selected.symbol}:${market.actualAdjust}:${period}`}
              bars={bars}
              symbol={market.selected.symbol}
              period={period}
              adjust={market.actualAdjust}
              user={`user:${loadSession()?.username ?? "unknown"}`}
              overlay={overlay}
              indicator={indicator}
              hasMore={market.hasMore}
              historyBoundary={market.historyBoundary}
              loadMore={market.loadMore}
            />
          </Suspense>
        ) : market.loading ? (
          <div className="chart-state">
            <RefreshCw className="animate-spin" size={18} />
            加载行情…
          </div>
        ) : market.error ? (
          <div className="chart-state">
            <p className="error">{market.error}</p>
            <button onClick={() => void market.refresh(true)}>重新同步</button>
          </div>
        ) : (
          <div className="chart-state">
            暂无数据
            <button onClick={() => void market.refresh(true)}>同步行情</button>
          </div>
        )}
        {!isIntraday && market.selected && market.loading &&
          bars.length > 0 &&
          market.barsScope === `${market.selected.symbol}:${market.adjust}` && (
            <span className="chart-loading-overlay">更新行情…</span>
          )}
        {!isIntraday && market.selected && !market.loading &&
          market.adjust === "qfq" &&
          market.actualAdjust === "raw" &&
          !market.error && (
            <span className="chart-loading-overlay">
              复权因子缺失，当前为未复权
            </span>
          )}
      </div>
      <div className="indicator-toolbar flex shrink-0 items-center gap-1 border-t border-border">
        <>
        {(["MA", "BOLL", "EMA"] as const).map((value) => (
          <button
            key={value}
            className={cn("indicator-button", overlay === value && "active")}
            onClick={() => setOverlay(overlay === value ? "none" : value)}
            aria-pressed={overlay === value}
          >
            {value}
          </button>
        ))}
        <span className="toolbar-divider" />
        {(["MACD", "KDJ", "RSI", "WR", "CCI"] as const).map((value) => (
          <button
            key={value}
            className={cn("indicator-button", indicator === value && "active")}
            onClick={() => setIndicator(value)}
            aria-pressed={indicator === value}
          >
            {value}
          </button>
        ))}
        </>
        <span className="ml-auto" />
        {isIntraday && <span className="intraday-source">15 秒刷新{view === "fiveDays" ? ` · ${new Set(live.points.map((point) => new Date(point.time).toLocaleDateString("zh-CN", {timeZone:"Asia/Shanghai"}))).size} 个交易日` : ""}</span>}
        <IconButton
          label="同步行情"
          disabled={isIntraday ? false : market.loading || !market.selected}
          onClick={() => isIntraday ? live.retry() : void market.refresh(true)}
        >
          <RefreshCw size={15} />
        </IconButton>
        <IconButton label="导出CSV" onClick={download} disabled={isIntraday || !bars.length}>
          <Download size={15} />
        </IconButton>
        {chatHidden && (
          <IconButton
            label="展开AI会话"
            className="ai-panel-toggle"
            aria-controls="ai-chat-panel"
            aria-expanded={false}
            onClick={() => {
              setExpanded(false);
              onShowChat();
            }}
          >
            <Sparkles />
          </IconButton>
        )}
      </div>
      <AppDialog
        open={settings}
        onOpenChange={setSettings}
        title="图表设置"
        icon={<Settings />}
        footer={
          <Button size="sm" onClick={() => setSettings(false)}>
            完成
          </Button>
        }
      >
        <label className="field-label">
          主图指标
          <AppSelect
            label="主图指标"
            variant="field"
            value={overlay}
            onChange={setOverlay}
            options={[
              { value: "MA", label: "移动平均线 MA" },
              { value: "BOLL", label: "布林带 BOLL" },
              { value: "EMA", label: "指数移动平均 EMA" },
              { value: "none", label: "隐藏均线" },
            ]}
          />
        </label>
        <label className="field-label">
          副图指标
          <AppSelect
            label="副图指标"
            variant="field"
            value={indicator}
            onChange={setIndicator}
            options={(["MACD", "KDJ", "RSI", "WR", "CCI"] as const).map(
              (value) => ({ value, label: value }),
            )}
          />
        </label>
      </AppDialog>
    </main>
  );
}
