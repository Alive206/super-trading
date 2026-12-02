import { useState } from "react";
import {
  Search,
  MoreHorizontal,
  Settings,
  Star,
  PanelLeftClose,
} from "lucide-react";
import { AppMenu } from "@/components/common/AppMenu";
import { AppDialog } from "@/components/common/AppDialog";
import { IconButton } from "@/components/common/IconButton";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { number } from "../lib/indicators";
import type { MarketState } from "../hooks/useMarket";
import type { MarketTab } from "../type";
import { STOCK_MIME } from "../lib/stock-reference";

export function StockList({
  market,
  onHide,
}: {
  market: MarketState;
  onHide: () => void;
}) {
  const [tab, setTab] = useState<MarketTab>("watchlist");
  const [manage, setManage] = useState(false);
  const q = market.query.trim().toLowerCase();
  const filtered = market.stocks.filter((s) =>
    q
      ? `${s.name}${s.symbol}${s.pinyinAbbr}`.toLowerCase().includes(q)
      : tab === "watchlist"
        ? market.watchlist.includes(s.symbol)
        : tab === "cn"
          ? ["SH", "SZ", "BJ"].includes(s.exchange)
          : s.exchange === (tab === "hk" ? "HK" : "US"),
  );
  return (
    <aside
      className="stock-list flex min-h-0 shrink-0 flex-col border-r border-border"
      aria-label="股票列表"
    >
      <div className="stock-search flex items-center gap-1">
        <label className="search-field flex min-w-0 flex-1 items-center gap-2">
          <Search size={19} />
          <input
            aria-label="搜索股票"
            placeholder="搜索股票 / 代码 / 拼音"
            value={market.query}
            onChange={(e) => market.setQuery(e.target.value)}
          />
        </label>
        <AppMenu
          label="股票列表操作"
          trigger={
            <IconButton label="股票列表操作">
              <MoreHorizontal />
            </IconButton>
          }
          items={[
            { label: "管理自选", onSelect: () => setManage(true) },
            {
              label: "同步当前股票",
              onSelect: () => void market.refresh(true),
            },
          ]}
        />
        <IconButton
          label="隐藏股票列表"
          aria-controls="stock-list-panel"
          aria-expanded={true}
          onClick={onHide}
        >
          <PanelLeftClose />
        </IconButton>
      </div>
      <div
        className="stock-tabs flex items-center border-b border-border"
        role="tablist"
        aria-label="市场"
      >
        {(
          [
            ["watchlist", "自选"],
            ["cn", "沪深"],
            ["hk", "港股"],
            ["us", "美股"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            className={cn("text-tab", tab === value && "active")}
            onClick={() => {
              setTab(value);
              market.setQuery("");
            }}
          >
            {label}
          </button>
        ))}
        <IconButton
          className="ml-auto"
          label="管理自选"
          onClick={() => setManage(true)}
        >
          <Settings size={16} />
        </IconButton>
      </div>
      <div className="stock-columns">
        <span>名称 / 代码</span>
        <span>最新价</span>
        <span>涨跌幅</span>
      </div>
      <div className="stock-rows min-h-0 flex-1 overflow-y-auto">
        {market.searching && <p className="empty-hint">搜索中…</p>}
        {filtered.map((stock) => {
          const bars = market.quotes[stock.symbol],
            last = bars?.at(-1),
            previous = bars?.at(-2);
          const price = last?.close;
          const change =
            last && previous
              ? ((last.close - previous.close) / previous.close) * 100
              : undefined;
          return (
            <div
              key={stock.symbol}
              className={cn(
                "stock-row",
                market.selected?.symbol === stock.symbol && "selected",
              )}
            >
              <IconButton
                label={`${market.watchlist.includes(stock.symbol) ? "移除自选" : "加入自选"} ${stock.name}`}
                className={cn(
                  "star-button",
                  market.watchlist.includes(stock.symbol) && "is-watched",
                )}
                disabled={market.busySymbol === stock.symbol}
                onClick={() => void market.toggleWatch(stock.symbol)}
              >
                <Star size={16} />
              </IconButton>
              <button
                type="button"
                className="stock-pick"
                draggable
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = "copy";
                  event.dataTransfer.setData(STOCK_MIME, JSON.stringify({
                    version: 1, symbol: stock.symbol, name: stock.name,
                  }));
                  event.dataTransfer.setData("text/plain", `${stock.name} (${stock.symbol})`);
                }}
                onClick={() => market.setSelected(stock)}
              >
                <span className="stock-name">
                  {stock.name}
                  <small>{stock.symbol}</small>
                </span>
                <span
                  className={cn(
                    "stock-price",
                    change !== undefined && (change >= 0 ? "up" : "down"),
                  )}
                >
                  {number(price)}
                </span>
                <span
                  className={cn(
                    "stock-change",
                    change !== undefined && (change >= 0 ? "up" : "down"),
                  )}
                >
                  {change === undefined
                    ? "—"
                    : `${change >= 0 ? "+" : ""}${number(change)}%`}
                </span>
              </button>
            </div>
          );
        })}
        {!filtered.length && !market.searching && (
          <p className="empty-hint">
            {q
              ? "未找到匹配股票"
              : tab === "hk" || tab === "us"
                ? "当前数据源暂不提供此市场"
                : "暂无股票，请先搜索添加自选"}
          </p>
        )}
      </div>
      <AppDialog
        open={manage}
        onOpenChange={setManage}
        title="管理自选"
        icon={<Star />}
        footer={
          <>
            <span className="mr-auto text-xs text-muted-foreground">
              {market.watchlist.length} 个自选
            </span>
            <Button size="sm" onClick={() => setManage(false)}>
              完成
            </Button>
          </>
        }
      >
        <div className="dialog-list">
          {market.watchlist.length ? (
            market.watchlist.map((symbol) => (
              <div key={symbol} className="dialog-list-row">
                <span className="dialog-list-text">
                  <span className="dialog-list-title">
                    {market.stocks.find((s) => s.symbol === symbol)?.name ??
                      symbol}
                  </span>
                  <small className="dialog-list-meta">{symbol}</small>
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  className="remove-watch"
                  aria-label={`移除自选 ${symbol}`}
                  disabled={!!market.busySymbol}
                  onClick={() => void market.toggleWatch(symbol)}
                >
                  {market.busySymbol === symbol ? "移除中…" : "移除"}
                </Button>
              </div>
            ))
          ) : (
            <div className="dialog-empty">
              <Star />
              <span>暂无自选股票</span>
            </div>
          )}
        </div>
      </AppDialog>
    </aside>
  );
}
