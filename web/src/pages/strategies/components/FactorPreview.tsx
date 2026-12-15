import type { Rule, StrategyDefinition, StrategyDraft } from '../type';

function formula(rule: Rule): string {
  if (rule.constant != null) return rule.constant;
  if (rule.field) {
    const label = ({open: '开盘价', high: '最高价', low: '最低价', close: '收盘价', volume: '成交量'} as Record<string, string>)[rule.field] ?? rule.field;
    return `${rule.lag ? `前${rule.lag}根的` : ''}${label}${rule.indicator ? `${rule.window}日均值` : ''}`;
  }
  const operators: Record<string, string> = {and: '且', or: '或', gt: '>', gte: '≥', lt: '<', lte: '≤', cross_above: '上穿', cross_below: '下穿', add: '+', sub: '−', mul: '×', div: '÷'};
  const children = rule.args?.length ? rule.args : [rule.left, rule.right].filter((item): item is Rule => !!item);
  return `(${children.map(formula).join(` ${operators[rule.op ?? ''] ?? '?'} `)})`;
}

export function FactorPreview({definition, result}: {definition: StrategyDefinition; result?: NonNullable<StrategyDraft['result']>}) {
  result ??= definition.generationReview ?? undefined;
  const validation = result?.validation;
  return <>
    {!!definition.factors?.length && <div className="mt-4 border-t border-border pt-3">
      <h3>模型生成的因子</h3>
      <p className="text-xs text-muted-foreground">条件满足计入权重，总分归一化为100分；缺失数据保留未知。{definition.minimumScore != null && `准入评分：${definition.minimumScore}分。`}</p>
      {definition.factors.map(factor => <div key={factor.id} className="mt-3">
        <strong>{factor.name}</strong><span className="ml-2 text-xs text-muted-foreground">权重 {factor.weight}</span>
        <p className="mt-1 text-sm">{factor.rationale}</p>
        <p className="text-sm">{formula(factor.condition)}</p>
        <p className="text-xs text-muted-foreground">依据：{factor.evidenceIds.join('、')}</p>
      </div>)}
    </div>}
    {validation && <div className="mt-4 border-t border-border pt-3">
      <h3>数据试算与历史检查</h3>
      <p className="text-sm">{validation.status === 'descriptive_only' ? '已完成描述性历史检查' : '尚未完成历史验证'}</p>
      <p className="text-xs text-muted-foreground">{validation.note}</p>
      {validation.screen && <p className="text-sm">{validation.screen.summary} · 数据日期 {validation.screen.dataDate ?? '未知'}{validation.screen.coverage && ` · 覆盖 ${validation.screen.coverage.eligible}/${validation.screen.coverage.total}`}</p>}
      {validation.screenMissing && <p className="text-sm">{validation.screenMissing}</p>}
      {validation.items.map(item => <p key={item.symbol} className="text-sm">{item.symbol} · {item.missing ?? `数据截至 ${item.dataDate}，可检查 ${item.observations} 个时点，触发 ${item.triggered} 次；随后5个行情样本平均涨幅 ${item.meanForward5SessionReturnPct == null ? '无样本' : `${item.meanForward5SessionReturnPct.toFixed(2)}%`}`}</p>)}
    </div>}
    {!!result?.missing?.length && <details className="strategy-disclosure"><summary>数据缺口（{result.missing.length}）</summary><ul>{result.missing.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}
    {!!result?.evidence?.length && <details className="strategy-disclosure"><summary>本轮市场依据（{result.evidence.length}）</summary>{result.evidence.map(item => <div key={item.id} className="mt-3"><p className="text-xs">{item.id} · {item.source} · 读取时间 {item.retrievedAt}（数据日期见原始资料）</p><pre className="max-h-64 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(item.data, null, 2)}</pre></div>)}</details>}
  </>;
}
