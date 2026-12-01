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
import { QuoteHeader } from "./QuoteHeader";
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
  const [period, setPeriod] = useState<Timeframe>("day");
  const [overlay, setOverlay] = useState<"MA" | "BOLL" | "EMA" | "none">("MA");
  const [indicator, setIndicator] = useState<Indicator>("MACD");
  const [settings, setSettings] = useState(false);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!expanded) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [expanded]);
  const bars = useMemo(
    () => aggregateBars(market.bars, period),
    [market.bars, period],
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
    a.download = `${market.selected.symbol}-${period}.csv`;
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
      <QuoteHeader stock={market.selected} bars={market.bars} />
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
            ["day", "日K"],
            ["week", "周K"],
            ["month", "月K"],
            ["quarter", "季K"],
            ["year", "年K"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            className={cn("text-tab", period === value && "active")}
            onClick={() => setPeriod(value)}
            aria-pressed={period === value}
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
          value={market.adjust}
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
      <div className="chart-legend flex items-center gap-4">
        <span>{overlay === "none" ? "K线" : overlay}</span>
        {averages.map((series) => (
          <span key={series.name} style={{ color: series.color }}>
            {series.name}: {number(series.values.at(-1) ?? undefined)}
          </span>
        ))}
      </div>
      <div className="relative min-h-0 flex-1">
        {bars.length > 0 &&
        market.barsScope === `${market.selected.symbol}:${market.adjust}` ? (
          <Suspense fallback={<div className="chart-state">加载图表…</div>}>
            <StockChart
              key={`${market.selected.symbol}:${market.actualAdjust}:${period}`}
              bars={bars}
              symbol={market.selected.symbol}
              period={period}
              adjust={market.actualAdjust}
              user={`user:${loadSession()?.username ?? "unknown"}`}
              overlay={overlay}
              indicator={indicator}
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
        {market.loading &&
          bars.length > 0 &&
          market.barsScope === `${market.selected.symbol}:${market.adjust}` && (
            <span className="chart-loading-overlay">更新行情…</span>
          )}
        {!market.loading &&
          market.adjust === "qfq" &&
          market.actualAdjust === "raw" &&
          !market.error && (
            <span className="chart-loading-overlay">
              复权因子缺失，当前为未复权
            </span>
          )}
      </div>
      <div className="indicator-toolbar flex shrink-0 items-center gap-1 border-t border-border">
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
        <span className="ml-auto" />
        <IconButton
          label="同步行情"
          disabled={market.loading}
          onClick={() => void market.refresh(true)}
        >
          <RefreshCw size={15} />
        </IconButton>
        <IconButton label="导出CSV" onClick={download} disabled={!bars.length}>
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
