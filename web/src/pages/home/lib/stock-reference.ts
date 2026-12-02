import { Element, Node } from "slate";
import type { Descendant } from "slate";

export const STOCK_MIME = "application/x-super-trading-stock";
export interface StockReference {
  version: 1;
  symbol: string;
  name: string;
}
export function parseStockReference(raw: string): StockReference | null {
  try {
    const value = JSON.parse(raw) as Partial<StockReference>;
    if (value.version !== 1 || typeof value.symbol !== "string" ||
      !/^\d{6}\.(SH|SZ|BJ)$/.test(value.symbol) || typeof value.name !== "string" ||
      !value.name.trim() || value.name.length > 80) return null;
    return { version: 1, symbol: value.symbol, name: value.name.trim() };
  } catch { return null; }
}

export function serializeMessage(nodes: Descendant[]): { text: string; symbols: string[] } {
  const symbols = new Set<string>();
  function text(node: Descendant): string {
    if (Element.isElement(node) && node.type === "stock") {
      symbols.add(node.symbol);
      return `${node.name} (${node.symbol})`;
    }
    return Element.isElement(node) ? node.children.map(text).join("") : Node.string(node);
  }
  return { text: nodes.map(text).join("\n").trim(), symbols: [...symbols] };
}
