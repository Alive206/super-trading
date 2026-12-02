import type { ToolTrace } from "../../../api";

export type ProcessBlock =
  | { kind: "commentary"; id: string; text: string }
  | { kind: "tools"; id: string; calls: ToolTrace[]; children: ToolTrace[] };

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
}

export function foldProcessSteps(steps: ToolTrace[]): ToolTrace[] {
  const latest = new Map<string, ToolTrace>();
  for (const step of steps) {
    const previous = latest.get(step.id);
    if (previous?.seq != null && step.seq != null && step.seq <= previous.seq) continue;
    latest.set(step.id, {
      ...previous, ...step,
      anchorSeq: previous?.anchorSeq ?? step.anchorSeq ?? step.seq,
      startedAt: previous?.startedAt ?? step.startedAt ?? step.time,
      finishedAt: step.finishedAt ?? (step.status !== "running" ? step.time : undefined),
    });
  }
  return [...latest.values()].sort((a,b)=>(a.anchorSeq ?? 0)-(b.anchorSeq ?? 0));
}

/** Public commentary and actual tools, excluding graph bookkeeping and private reasoning. */
export function processBlocks(steps: ToolTrace[]): ProcessBlock[] {
  const folded = foldProcessSteps(steps);
  const calls = folded.filter(step => step.kind === "tool" || (!step.node && (
    step.arguments != null || step.id.startsWith("tool-") || step.id.startsWith("draw-"))));
  const toolIds = new Set(calls.map(call=>call.id));
  const blocks: ProcessBlock[] = [];
  for (const step of folded) {
    if (step.node === "agent") {
      const summary = record(step.result).summary;
      if (typeof summary === "string" && summary.trim())
        blocks.push({kind:"commentary",id:step.id,text:summary.trim()});
    }
    if (!toolIds.has(step.id)) continue;
    let group = blocks.at(-1);
    if (group?.kind !== "tools") {
      group = {kind:"tools",id:step.id,calls:[],children:[]};
      blocks.push(group);
    }
    group.calls.push(step);
  }
  for (const block of blocks) {
    if (block.kind !== "tools") continue;
    const owners = new Set(block.calls.map(call=>call.id));
    block.children = folded.filter(step=>!toolIds.has(step.id) && !!step.parentId && owners.has(step.parentId));
  }
  return blocks;
}

export function toolLabel(step: ToolTrace): string {
  const labels: Record<string,string> = {
    search_symbols:"搜索了标的",get_bars:"查询了日线",get_quote:"查询了报价",
    get_intraday:"查询了分时",get_stock_news:"查询了新闻",get_fund_flow:"查询了个股资金流",
    get_financials:"查询了财务披露",get_watchlist:"读取了自选股",get_hot_stocks:"查询了人气榜",
    get_market_indices:"查询了市场指数",get_sector_overview:"查询了板块",analyze_technical:"分析并绘制了图表",
  };
  if(step.status === "running") return `正在${step.title}`;
  if(step.status === "failed") return `${step.title}未完成`;
  return labels[step.tool ?? ""] ?? `已${step.title}`;
}

export function groupLabel(calls: ToolTrace[]): string {
  return [...new Set(calls.map(toolLabel))].join("、");
}

export function toolTarget(step: ToolTrace): string {
  const args=record(step.arguments);
  return [args.symbol,args.query].filter(value=>typeof value === "string").join(" · ");
}

export function toolResultLines(value: unknown): string[] {
  const result=record(value);
  const evidence=Array.isArray(result.evidence)?result.evidence:[];
  const lines=evidence.flatMap(item=>typeof record(item).text === "string"?[String(record(item).text)]:[]);
  for(const key of ["observations","missing","problems"]){
    if(Array.isArray(result[key]))lines.push(...result[key].filter((item):item is string=>typeof item === "string"));
  }
  if(typeof result.renderStatus === "string")lines.push(result.renderStatus);
  return [...new Set(lines)];
}
