export const panelBounds = {
  stocks: { min: 220, max: 420, default: 260 },
  chat: { min: 280, max: 600, default: 360 },
} as const;
export const minimumChartWidth = 480;
export interface WorkspaceLayout {
  stocksWidth: number;
  chatWidth: number;
  stocksHidden: boolean;
  chatHidden: boolean;
}
export const defaultLayout: WorkspaceLayout = {
  stocksWidth: 260,
  chatWidth: 360,
  stocksHidden: false,
  chatHidden: false,
};
export function panelWidth(panel: "stocks" | "chat", value: number) {
  const bounds = panelBounds[panel];
  return Number.isFinite(value)
    ? Math.round(Math.max(bounds.min, Math.min(bounds.max, value)))
    : bounds.default;
}
export function readLayout(raw: string | null): WorkspaceLayout {
  try {
    const parsed = JSON.parse(raw ?? "null");
    if (parsed?.version !== 1) return { ...defaultLayout };
    return {
      stocksWidth:
        typeof parsed.stocksWidth === "number"
          ? panelWidth("stocks", parsed.stocksWidth)
          : defaultLayout.stocksWidth,
      chatWidth:
        typeof parsed.chatWidth === "number"
          ? panelWidth("chat", parsed.chatWidth)
          : defaultLayout.chatWidth,
      stocksHidden: parsed.stocksHidden === true,
      chatHidden: parsed.chatHidden === true,
    };
  } catch {
    return { ...defaultLayout };
  }
}
export function fitPanels(layout: WorkspaceLayout, available: number) {
  const minimum =
    minimumChartWidth +
    (layout.stocksHidden ? 0 : panelBounds.stocks.min) +
    (layout.chatHidden ? 0 : panelBounds.chat.min);
  const space = Math.max(minimum, available);
  let stocks = layout.stocksHidden
    ? 0
    : panelWidth("stocks", layout.stocksWidth);
  let chat = layout.chatHidden ? 0 : panelWidth("chat", layout.chatWidth);
  const overflow = Math.max(0, stocks + chat + minimumChartWidth - space);
  const stocksRoom = layout.stocksHidden ? 0 : stocks - panelBounds.stocks.min;
  const chatRoom = layout.chatHidden ? 0 : chat - panelBounds.chat.min;
  if (overflow > 0 && stocksRoom + chatRoom > 0) {
    const stocksReduction = Math.min(
      stocksRoom,
      Math.round((overflow * stocksRoom) / (stocksRoom + chatRoom)),
    );
    stocks -= stocksReduction;
    chat -= Math.min(chatRoom, overflow - stocksReduction);
  }
  return {
    stocks,
    chat,
    minimum,
    stocksMax: Math.min(
      panelBounds.stocks.max,
      space - minimumChartWidth - chat,
    ),
    chatMax: Math.min(panelBounds.chat.max, space - minimumChartWidth - stocks),
  };
}
