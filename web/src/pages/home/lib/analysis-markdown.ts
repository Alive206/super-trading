import type { Root, PhrasingContent } from "mdast";
import { visit } from "unist-util-visit";

export function analysisText(text: string): string {
  const directions: Record<string, string> = { neutral: "中性", up: "看涨", down: "看跌" };
  return text.replace(/\b(neutral|up|down)\s*[（(]\s*(中性|看涨|看跌)\s*[）)]/gi,
    (match, word: string, label: string) => directions[word.toLowerCase()] === label ? label : match)
    .replace(/(方向(?:判断)?\s*[:：]\s*)(neutral|up|down)\b/gi,
      (_, prefix: string, word: string) => prefix + directions[word.toLowerCase()])
    .replace(/(成交量(?:为|高于|低于|超过|达到|：|:)?\s*)(\d{5,})(?![\d.,万亿手%])(?:\s*股)?/g,
      (_, label: string, raw: string) => `${label}${(Number(raw) / 10000).toLocaleString("zh-CN", { maximumFractionDigits: 4 })} 万股`);
}

// Transform Markdown text nodes, never code, link destinations or raw HTML.
export function remarkAnalysis() {
  return (tree: Root) => {
    visit(tree, "text", (node, index, parent) => {
      if (index == null || !parent || ["link", "linkReference"].includes(parent.type)) return;
      const value = analysisText(node.value);
      const children: PhrasingContent[] = [];
      let start = 0;
      for (const match of value.matchAll(/\[(E[1-9]\d*)\]/g)) {
        const position = match.index!;
        if (position > start) children.push({ type: "text", value: value.slice(start, position) });
        children.push({ type: "link", url: `#evidence-${match[1]}`, children: [
          { type: "text", value: match[1].slice(1) },
        ] });
        start = position + match[0].length;
      }
      if (!children.length) { node.value = value; return; }
      if (start < value.length) children.push({ type: "text", value: value.slice(start) });
      parent.children.splice(index, 1, ...children as typeof parent.children);
      return index + children.length;
    });
  };
}

export function safeSourceURL(value: string | null | undefined): string | null {
  try {
    const url = new URL(value ?? "");
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password
      ? url.href : null;
  } catch { return null; }
}

export function unwrapAnalysisMarkdown(value: string): string {
  // Some older replies wrap the entire report in a Markdown code fence.
  // Preserve actual programming examples and partial streaming fences.
  const match = /^\s*```(?:markdown|md)?\s*\n([\s\S]*?)\n```\s*$/i.exec(value);
  return match && /^(?:\*\*|#{1,6}\s|结论[：:])/m.test(match[1]) ? match[1] : value;
}
