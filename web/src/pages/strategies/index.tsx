import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Plus, RefreshCw, Play, Pause, Archive, Pencil, Search, ChevronRight, Workflow, Clock3, List } from 'lucide-react';
import { errorMessage } from '@/api';
import { Button } from '@/components/ui/button';
import { AppDialog } from '@/components/common/AppDialog';
import { cn } from '@/lib/utils';
import { createClientId } from '@/lib/client-id';
import { FactorPreview } from './components/FactorPreview';
import { StrategyEditor } from './components/StrategyEditor';
import { listStrategies, getStrategy, listExecutions, startStrategy, updateStrategy, formatTime, statusText, universeText } from './lib';
import type { Strategy, StrategyExecution } from './type';

export default function StrategiesPage() {
  const {id} = useParams();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [search] = useSearchParams();
  const [items, setItems] = useState<Strategy[]>([]);
  const [selected, setSelected] = useState<Strategy | null>(null);
  const [runs, setRuns] = useState<StrategyExecution[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [archive, setArchive] = useState(false);
  const [revision, refresh] = useState(0);
  const [page, setPage] = useState(1);
  const [runPage, setRunPage] = useState(1);
  const [total, setTotal] = useState(0);
  useEffect(() => {
    if (id === 'new') return;
    let active = true;
    const load = async () => {
      try {
        const list = await listStrategies(page);
        if (!id && list.items.length && window.matchMedia('(min-width: 651px)').matches) {navigate(`/strategies/${list.items[0].id}`, {replace: true}); return;}
        const detail = id ? await getStrategy(Number(id)) : null;
        const history = detail ? await listExecutions(detail.id, runPage) : {items: []};
        if (active) {setItems(list.items); setTotal(list.total); setSelected(detail); setRuns(history.items); setError('');}
      } catch (err) { if (active) setError(errorMessage(err)); }
      finally { if (active) setLoading(false); }
    };
    void load(); const timer = window.setInterval(() => void load(), 10000);
    return () => {active = false; clearInterval(timer);};
  }, [id, revision, page, runPage, navigate]);
  async function action(kind: 'run' | 'toggle' | 'archive') {
    if (!selected || busy) return;
    setBusy(true); setError('');
    try {
      if (kind === 'run') await startStrategy(selected.id, createClientId());
      else await updateStrategy(selected.id, {expectedVersion: selected.version, status: kind === 'archive' ? 'archived' : selected.status === 'enabled' ? 'paused' : 'enabled'});
      refresh(n => n + 1); setArchive(false);
    } catch (err) {setError(errorMessage(err));} finally {setBusy(false);}
  }
  if (id === 'new') return <StrategyEditor/>;
  if (search.get('edit') === 'true' && selected) return <StrategyEditor key={`${selected.id}-${selected.version}`} existing={selected}/>;
  return <main className="feature-page flex min-h-0 flex-1 flex-col">
    <header className="feature-header"><Link className="mobile-strategy-list" to="/strategies" aria-label="返回策略列表"><List size={16}/></Link><Workflow size={16} className="text-muted-foreground"/><h1>策略中心</h1><span className="workspace-caption">研究 · 筛选 · 持续跟踪</span><span className="flex-1"/><Button variant="ghost" size="sm" onClick={() => refresh(n => n + 1)} aria-label="刷新策略"><RefreshCw size={14}/></Button><Button size="sm" asChild><Link to="/strategies/new"><Plus size={14}/>新建策略</Link></Button></header>
    {error && <p className="error px-6 pt-3" role="alert">{error}</p>}
    <div className="strategy-layout min-h-0 flex flex-1">
      <aside className={cn('strategy-list border-r border-border overflow-y-auto', id && 'strategy-list-with-detail')} aria-label="策略列表">
        <div className="strategy-list-heading"><strong>策略列表</strong><span>{total} 项</span></div>
        <label className="workspace-search"><Search size={14}/><input aria-label="搜索策略" placeholder="搜索策略名称" value={query} onChange={e => setQuery(e.target.value)}/></label>
        {items.filter(item => item.name.includes(query)).map(item => <Link key={item.id} to={`/strategies/${item.id}`} className={cn('strategy-list-item', Number(id) === item.id && 'selected')}>
          <div className="flex justify-between gap-2"><strong>{item.name}</strong><span className={cn('strategy-state', `is-${item.status}`)}><i/>{statusText[item.status]}</span></div>
          <p className="strategy-list-schedule"><Clock3 size={12}/>{item.schedule_time} · {item.trading_days_only ? '交易日' : '每天'}</p>
          <p className="mt-2 mb-0 truncate text-xs text-muted-foreground">{universeText(item.definition)}</p>
        </Link>)}
        {!items.length && <p className="p-5 text-muted-foreground">{loading ? '加载中…' : '暂无策略'}</p>}
        {total > 20 && <div className="flex justify-between p-3"><Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>上一页</Button><Button variant="ghost" size="sm" disabled={page * 20 >= total} onClick={() => setPage(p => p + 1)}>下一页</Button></div>}
      </aside>
      <section className="strategy-detail-scroll min-w-0 flex-1 overflow-y-auto">
        {selected ? <>
          <div className="strategy-detail-content">
          <section className="strategy-detail-card strategy-overview">
            <div className="flex flex-wrap items-start justify-between gap-4"><div className="min-w-0"><h2 className="mb-2">{selected.name}</h2><p className="strategy-run-meta">{selected.trading_days_only ? '交易日' : '每天'} {selected.schedule_time} · 北京时间 · 站内{selected.email_enabled ? ' / 邮件' : ''}</p></div><div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={busy || selected.status === 'archived'} onClick={() => void action('toggle')}>{selected.status === 'enabled' ? <Pause size={13}/> : <Play size={13}/>}{selected.status === 'enabled' ? '暂停' : '启用'}</Button>
              <Button size="sm" disabled={busy || selected.status === 'archived'} onClick={() => void action('run')}>立即执行</Button>
              {selected.status !== 'archived' && <Button size="sm" variant="ghost" asChild><Link to={`/strategies/${selected.id}?edit=true`}><Pencil size={13}/>编辑</Link></Button>}
              <Button size="sm" variant="ghost" disabled={busy || selected.status === 'archived'} onClick={() => setArchive(true)} aria-label="归档策略"><Archive size={13}/></Button>
            </div></div>
            <div className="strategy-overview-meta"><span className={cn('strategy-state', `is-${selected.status}`)}>{statusText[selected.status]}</span><span>版本 {selected.version}</span><span>下次执行 {formatTime(selected.next_run_at)}</span></div>
          </section>
          <section className="strategy-detail-card"><div className="strategy-card-heading"><div><h3>策略规则</h3><p>{universeText(selected.definition)} · 日线 · {selected.definition.adjust === 'raw' ? '不复权' : '前复权'}</p></div></div><p className="strategy-explanation">{selected.explanation}</p>
            <FactorPreview definition={selected.definition}/>
            {!!selected.definition.assumptions?.length && <details className="strategy-disclosure"><summary>采用的默认参数</summary><ul className="strategy-assumptions">{selected.definition.assumptions.map((item, i) => <li key={i}>{item}</li>)}</ul></details>}
            <details className="strategy-disclosure"><summary>查看原始描述</summary><p className="mt-3 whitespace-pre-wrap">{selected.prompt}</p></details></section>
          <section className="strategy-detail-card"><div className="strategy-card-heading"><h3>运行记录</h3><span>{runs.length ? `${runs.length} 条` : '最近记录'}</span></div>{runs.length ? <div className="overflow-x-auto"><table className="feature-table"><thead><tr><th>计划时间</th><th>版本</th><th>状态与结果</th><th>邮件</th><th/></tr></thead><tbody>{runs.map(run => <tr key={run.id}><td>{formatTime(run.scheduled_for)}</td><td>{run.version}</td><td><span className={cn("run-status", `is-${run.status}`)}>{statusText[run.status] ?? run.status}</span><span className="run-summary" title={run.result?.summary}>{run.result?.summary ?? "—"}</span></td><td>{run.delivery_status ? statusText[run.delivery_status] : '—'}</td><td><Link className="report-link" to={`/strategies/${selected.id}/runs/${run.id}`}>报告<ChevronRight size={13}/></Link></td></tr>)}</tbody></table></div> : <div className="strategy-runs-empty">暂无运行记录</div>}
            <div className="mt-4 flex gap-2"><Button variant="ghost" size="sm" disabled={runPage === 1} onClick={() => setRunPage(p => p - 1)}>上一页</Button><Button variant="ghost" size="sm" disabled={runs.length < 20} onClick={() => setRunPage(p => p + 1)}>下一页</Button></div>
          </section>
          </div>
        </> : <div className="feature-empty">{loading ? '加载中…' : '创建一个策略，开始持续跟踪市场'}</div>}
      </section>
    </div>
    <AppDialog title="归档策略" description="归档后停止后续执行，保留已有报告。" open={archive} onOpenChange={setArchive} footer={<><Button variant="outline" onClick={() => setArchive(false)}>取消</Button><Button disabled={busy} onClick={() => void action('archive')}>归档</Button></>}><p>{selected?.name}</p></AppDialog>
  </main>;
}
