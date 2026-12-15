import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, FileText } from 'lucide-react';
import { errorMessage } from '@/api';
import { AnalysisMessage } from '@/pages/home/components/AnalysisMessage';
import { formatTime, getExecution, statusText } from '@/pages/strategies/lib';
import type { RuleResult, StrategyExecution } from '@/pages/strategies/type';

function Condition({item}: {item: RuleResult}) {
  return <div className="condition-row"><div className="flex justify-between gap-4"><span>{item.rule}</span><span className="shrink-0 text-muted-foreground">{item.value === true ? '满足' : item.value === false ? '不满足' : '数据不足'}</span></div>{item.left != null && <p className="mt-2 mb-0 text-xs text-muted-foreground">实际值 {item.left} · 对比值 {item.right ?? '缺失'}</p>}{item.children?.map((child, index) => <Condition key={index} item={child}/>)}</div>;
}
export default function StrategyReportPage() {
  const {id, runId} = useParams();
  const [run, setRun] = useState<StrategyExecution | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    const load = () => getExecution(Number(id), Number(runId)).then(value => {if (active) {setRun(value); setError('');}}).catch(err => {if (active) setError(errorMessage(err));});
    void load(); const timer = setInterval(() => void load(), 5000);
    return () => {active = false; clearInterval(timer);};
  }, [id, runId]);
  return <main className="feature-page min-h-0 flex-1 overflow-y-auto"><header className="feature-header"><Link to={`/strategies/${id}`} aria-label="返回策略"><ArrowLeft size={16}/></Link><FileText size={15} className="text-muted-foreground"/><h1>策略报告</h1><span className="workspace-caption">运行记录 / {runId}</span></header>
    {error && <p role="alert" className="error feature-section">{error}</p>}
    {run ? <article className="report-content feature-section"><div className="report-heading"><span className={`run-status is-${run.status}`}>{statusText[run.status] ?? run.status}</span><h2>策略研究结果</h2><p>{run.result?.summary ?? statusText[run.status]}</p></div><p className="text-xs text-muted-foreground">{formatTime(run.scheduled_for)} · 策略版本 {run.version} · 数据日期 {run.result?.dataDate ?? '未知'}{run.result?.adjust && ` · ${run.result.adjust === 'raw' ? '不复权' : '前复权'}`}</p>{run.error && <p className="error">{run.error}</p>}
      {run.result?.coverage && <section className="strategy-preview mt-5"><div className="panel-label">筛选范围与覆盖</div><div className="coverage-metrics"><div><span>市场范围</span><strong>{run.result.coverage.total.toLocaleString()}<small>只</small></strong></div><div><span>已扫描</span><strong>{run.result.coverage.scanned.toLocaleString()}<small>只</small></strong></div><div><span>可计算</span><strong>{run.result.coverage.eligible.toLocaleString()}<small>只</small></strong></div><div><span>符合条件</span><strong>{run.result.coverage.matched.toLocaleString()}<small>只</small></strong></div></div><progress className="coverage-progress" value={run.result.coverage.eligible} max={Math.max(1, run.result.coverage.total)} aria-label="可计算标的覆盖率"/><p className="text-xs text-muted-foreground">缺少最新行情 {run.result.coverage.missing} 只 · 样本不足 {run.result.coverage.insufficient} 只 · 复权因子缺失 {run.result.coverage.unadjusted} 只</p>{run.result.rankingScope === 'covered' && <p>排名仅适用于已覆盖标的，不能代表完整市场。</p>}{run.result.coverage.timedOut && <p>达到取数时限，尚未扫描完全部标的。</p>}</section>}
      {run.result?.items?.map(item => <section className="report-stock" key={item.symbol}><h3>{item.rank && `${item.rank}. `}{item.name ? `${item.name}（${item.symbol}）` : item.symbol}</h3>{item.score != null && <p className="text-xs text-muted-foreground">{item.factorScore != null ? '因子评分' : '区间涨幅'} {Number(item.score).toFixed(2)}{item.factorScore != null ? '分' : '%'}</p>}<details className="report-conditions" open={run.result?.items?.length === 1}><summary>查看条件与因子计算</summary><Condition item={item}/>{item.factors?.map(factor => <div key={factor.id} className="mt-3"><p className="text-xs text-muted-foreground">{factor.name} · 权重 {factor.weight}</p><Condition item={factor}/></div>)}</details>{item.missing.map((missing, i) => <p className="text-muted-foreground" key={i}>{missing}</p>)}</section>)}
      {run.result?.researchError && <p className="error mt-4">{run.result.researchError}</p>}
      {run.result?.answer && <section className="analysis-report mt-8 border-t border-border pt-6"><AnalysisMessage content={run.result.answer} runId={run.run_id}/></section>}
      {run.delivery_status && <p className="mt-6 text-xs text-muted-foreground">邮件：{statusText[run.delivery_status] ?? run.delivery_status}</p>}
    </article> : !error && <div className="feature-empty">加载中…</div>}
  </main>;
}
