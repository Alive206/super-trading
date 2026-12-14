import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, LoaderCircle } from 'lucide-react';
import { errorMessage, request } from '@/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { AppSelect } from '@/components/common/AppSelect';
import { createClientId } from '@/lib/client-id';
import { generateStrategy, getDraft, saveStrategy, updateStrategy, universeText } from '../lib';
import type { Profile, Strategy, StrategyDraft } from '../type';

export function StrategyEditor({ existing }: {existing?: Strategy}) {
  const navigate = useNavigate();
  const [prompt, setPrompt] = useState(existing?.prompt ?? '');
  const [draft, setDraft] = useState<StrategyDraft | null>(null);
  const [clock, setClock] = useState(existing?.schedule_time ?? '16:00');
  const [tradingOnly, setTradingOnly] = useState(existing?.trading_days_only ?? true);
  const [email, setEmail] = useState(existing?.email_enabled ?? false);
  const [mode, setMode] = useState<'always' | 'triggered'>(existing?.notify_mode ?? 'always');
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const generationKey = useRef<string | null>(null);
  const saveKey = useRef<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  function changePrompt(value: string) {
    setPrompt(value); setDraft(null); setError(''); generationKey.current = null; saveKey.current = null;
  }
  useEffect(() => {if (draft && ['failed', 'clarification'].includes(draft.status)) generationKey.current = null;}, [draft]);
  useEffect(() => { let active = true; request<Profile>('GET', '/account/profile').then(value => {if (active) setProfile(value);}).catch(() => undefined); return () => {active = false;}; }, []);
  useEffect(() => {
    if (!draft || !['queued', 'running'].includes(draft.status)) return;
    let active = true;
    const timer = window.setTimeout(() => { getDraft(draft.id).then(value => {if (active) { setDraft(value); setError(''); }}).catch(err => { if (active) {setError(errorMessage(err)); setRetry(n => n + 1);} }); }, 1500);
    return () => {active = false; window.clearTimeout(timer);};
  }, [draft, retry]);
  const pending = busy || !!draft && ['queued', 'running'].includes(draft.status);
  async function generate() {
    if (busy || !prompt.trim()) return;
    setBusy(true); setError('');
    generationKey.current ??= createClientId();
    try { const result = await generateStrategy(prompt, generationKey.current); setDraft(result); if (['failed', 'clarification'].includes(result.status)) generationKey.current = null; }
    catch (err) { setError(errorMessage(err)); }
    finally {setBusy(false);}
  }
  async function save(enabled: boolean) {
    if (saving || draft?.status !== 'ready') return;
    setSaving(true); setError('');
    const body = {draftId: draft.id, status: enabled ? 'enabled' : 'draft', scheduleTime: clock, tradingDaysOnly: tradingOnly, emailEnabled: email, notifyMode: mode};
    try {
      saveKey.current ??= createClientId();
      const result = existing ? await updateStrategy(existing.id, {...body, expectedVersion: existing.version}) : await saveStrategy({...body, clientRequestId: saveKey.current});
      navigate(`/strategies/${result.id}`);
    } catch (err) {setError(errorMessage(err));} finally {setSaving(false);}
  }
  return <main className="feature-page flex min-h-0 flex-1 flex-col">
    <header className="feature-header"><Link to={existing ? `/strategies/${existing.id}` : '/strategies'} aria-label="返回策略"><ArrowLeft size={16}/></Link><h1>{existing ? '编辑策略' : '新建策略'}</h1></header>
    <div className="strategy-editor-grid min-h-0 flex-1 overflow-y-auto">
      <section className="feature-section border-r border-border">
        <label htmlFor="strategy-prompt" className="feature-label">策略描述</label>
        <textarea id="strategy-prompt" value={prompt} maxLength={4000} disabled={pending || saving}
          onChange={event => changePrompt(event.target.value)}
          placeholder="例如：每天从全市场选出近一个月上涨趋势最强的5只股票。" rows={6}/>
        {!draft && <div className="strategy-examples mt-3"><Button variant="outline" size="sm" disabled={pending || saving} onClick={() => changePrompt('每天从全市场选出近一个月上涨趋势最强的5只股票')}>全市场趋势前5只</Button><Button variant="outline" size="sm" disabled={pending || saving} onClick={() => changePrompt('每天观察自选股，找出放量上涨的股票')}>自选股放量上涨</Button></div>}
        <div className="mt-4 flex items-center gap-3"><Button disabled={pending || saving || prompt.trim().length < 5} onClick={() => void generate()}>{pending && <LoaderCircle className="animate-spin"/>}{pending ? '生成中…' : draft?.status === 'ready' ? '重新生成' : '生成策略'}</Button><span className="text-xs text-muted-foreground">参数自动补齐，预览后确认</span></div>
        {draft?.result?.questions?.map((question, i) => <p className="mt-4 text-sm" key={i}>{question}</p>)}
        {draft && ['clarification', 'failed'].includes(draft.status) && <p className="text-xs text-muted-foreground">补充描述后重新生成。</p>}
        {error && <p role="alert" className="error mt-4">{error}</p>}
      </section>
      <section className="feature-section">
        <h2>规则预览</h2>
        {draft?.status === 'ready' && draft.result?.definition ? <div className="strategy-preview">
          <strong>{draft.result.definition.name}</strong><p className="mt-3 text-muted-foreground">{universeText(draft.result.definition)} · 日线 · {draft.result.definition.adjust === 'raw' ? '不复权' : '前复权'}</p>
          <p>{draft.result.explanation}</p>
          {!!draft.result.definition.assumptions?.length && <div className="mt-4 border-t border-border pt-3"><span className="text-xs text-muted-foreground">采用的默认参数</span><ul className="strategy-assumptions mt-2">{draft.result.definition.assumptions.map((item, i) => <li key={i}>{item}</li>)}</ul></div>}
        </div> : <p className="text-muted-foreground">{pending ? '正在解析标的与条件…' : '生成后查看标的及执行条件'}</p>}
        <div className="strategy-schedule-summary mt-6"><span>{tradingOnly ? '交易日' : '每天'} {clock} · 站内{email ? ' / 邮件' : ''} · {mode === 'always' ? '每次完成通知' : '仅条件满足通知'}</span><Button size="sm" variant="ghost" aria-expanded={settingsOpen} aria-controls="strategy-settings" onClick={() => setSettingsOpen(value => !value)}>{settingsOpen ? '收起设置' : '调整设置'}</Button></div>
        {settingsOpen && <div id="strategy-settings" className="feature-fields">
          <label>执行时间（北京时间）<Input type="time" min="16:00" value={clock} onChange={e => setClock(e.target.value)}/></label>
          <label>执行日期<AppSelect variant="field" label="执行日期" value={tradingOnly ? 'trading' : 'daily'} onChange={v => setTradingOnly(v === 'trading')} options={[{value: 'trading', label: '仅交易日'}, {value: 'daily', label: '每天'}]}/></label>
          <label>通知条件<AppSelect variant="field" label="通知条件" value={mode} onChange={setMode} options={[{value: 'always', label: '每次完成'}, {value: 'triggered', label: '仅条件满足'}]}/></label>
          <div><span className="feature-label">通知渠道</span><p className="text-sm text-muted-foreground">站内消息</p><label className="check-label"><input type="checkbox" checked={email} onChange={e => setEmail(e.target.checked)} disabled={!profile?.mailAvailable || !profile?.emailVerified}/>邮件通知</label>
            {!profile?.emailVerified && <Link className="text-xs underline text-muted-foreground" to="/settings">绑定并验证邮箱</Link>}
            {profile && !profile.mailAvailable && <p className="mt-2 text-xs text-muted-foreground">邮件服务尚未配置</p>}</div>
        </div>}
        <div className="mt-6 flex gap-3"><Button disabled={draft?.status !== 'ready' || saving} onClick={() => void save(true)}>{saving ? '保存中…' : '确认并启用'}</Button><Button variant="ghost" disabled={draft?.status !== 'ready' || saving} onClick={() => void save(false)}>保存草稿</Button></div>
      </section>
    </div>
  </main>;
}
