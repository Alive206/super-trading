import { useMarket } from "./hooks/useMarket";
import { useRef } from "react";
import type { StockItem } from "@/api";
import { StockList } from "./components/StockList";
import { ChartWorkspace } from "./components/ChartWorkspace";
import { ChatPanel, type ChatPanelHandle } from "./components/ChatPanel";
import { ResizablePanel } from "@/components/common/ResizablePanel";
import { useWorkspaceLayout } from "./hooks/useWorkspaceLayout";
import { panelBounds } from "./lib/workspace-layout";

export default function HomePage() {
  const market = useMarket();
  const containerRef = useRef<HTMLDivElement>(null);
  const panels = useWorkspaceLayout(containerRef);
  const chatRef = useRef<ChatPanelHandle>(null);
  function analyzeStock(stock: StockItem) {
    market.setSelected(stock);
    panels.toggle("chat", false);
    chatRef.current?.analyze(stock);
  }
  return (
    <div
      ref={containerRef}
      className="trading-workspace flex min-h-0 flex-1"
      style={{ minWidth: panels.fitted.minimum }}
    >
      <ResizablePanel
        id="stock-list-panel"
        label="股票列表"
        side="right"
        width={panels.fitted.stocks || panels.layout.stocksWidth}
        min={panelBounds.stocks.min}
        max={panels.fitted.stocksMax}
        hidden={panels.layout.stocksHidden}
        onResize={(width) => panels.resize("stocks", width)}
        onReset={() => panels.reset("stocks")}
      >
        <StockList
          market={market}
          onAnalyze={analyzeStock}
          onHide={() => panels.toggle("stocks", true)}
        />
      </ResizablePanel>
      <ChartWorkspace
        market={market}
        stocksHidden={panels.layout.stocksHidden}
        chatHidden={panels.layout.chatHidden}
        onShowStocks={() => panels.toggle("stocks", false)}
        onShowChat={() => {
          panels.toggle("chat", false);
        }}
      />
      <ResizablePanel
        id="ai-chat-panel"
        label="AI会话"
        side="left"
        width={panels.fitted.chat || panels.layout.chatWidth}
        min={panelBounds.chat.min}
        max={panels.fitted.chatMax}
        hidden={panels.layout.chatHidden}
        onResize={(width) => panels.resize("chat", width)}
        onReset={() => panels.reset("chat")}
      >
        <ChatPanel
          ref={chatRef}
          stock={market.selected}
          onHide={() => panels.toggle("chat", true)}
        />
      </ResizablePanel>
    </div>
  );
}
