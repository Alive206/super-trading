import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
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
  return <main className="feature-page min-h-0 flex-1 overflow-y-auto"><header className="feature-header"><Link to={`/strategies/${id}`} aria-label="返回策略"><ArrowLeft size={16}/></Link><h1>策略报告</h1></header>
    {error && <p role="alert" className="error feature-section">{error}</p>}
    {run ? <article className="report-content feature-section"><h2>{run.result?.summary ?? statusText[run.status]}</h2><p className="text-xs text-muted-foreground">{formatTime(run.scheduled_for)} · 策略版本 {run.version} · 数据日期 {run.result?.dataDate ?? '未知'}</p>{run.error && <p className="error">{run.error}</p>}
      {run.result?.items?.map(item => <section className="mt-6 border-t border-border pt-4" key={item.symbol}><h3>{item.symbol}</h3><Condition item={item}/>{item.missing.map((missing, i) => <p className="text-muted-foreground" key={i}>{missing}</p>)}</section>)}
      {run.result?.researchError && <p className="error mt-4">{run.result.researchError}</p>}
      {run.result?.answer && <section className="analysis-report mt-8 border-t border-border pt-6"><AnalysisMessage content={run.result.answer} runId={run.run_id}/></section>}
      {run.delivery_status && <p className="mt-6 text-xs text-muted-foreground">邮件：{statusText[run.delivery_status] ?? run.delivery_status}</p>}
    </article> : !error && <div className="feature-empty">加载中…</div>}
  </main>;
}
