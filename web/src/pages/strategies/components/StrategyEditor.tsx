import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, LoaderCircle, Sparkles, ScanLine, SlidersHorizontal, CalendarClock } from 'lucide-react';
import { errorMessage, request } from '@/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { AppSelect } from '@/components/common/AppSelect';
import { createClientId } from '@/lib/client-id';
import { generateStrategy, getDraft, saveStrategy, updateStrategy, universeText } from '../lib';
import { FactorPreview } from './FactorPreview';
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
      <section className="feature-section editor-input-panel">
        <div className="editor-section-heading"><span className="step-number">01</span><div><h2>描述你的研究想法</h2><p>用自然语言说明范围与目标，让模型设计可计算的因子。</p></div></div>
        <label htmlFor="strategy-prompt" className="feature-label">研究目标</label>
        <textarea id="strategy-prompt" value={prompt} maxLength={4000} disabled={pending || saving}
          onChange={event => changePrompt(event.target.value)}
          placeholder="例如：结合市场环境，自主设计趋势、动量和量能因子，从全市场寻找趋势刚启动的5只股票。" rows={6}/>
        {!draft && <div className="strategy-examples mt-3"><button type="button" className="strategy-example-link" disabled={pending || saving} onClick={() => changePrompt('每天从全市场选出近一个月上涨趋势最强的5只股票')}>全市场趋势前5只</button><button type="button" className="strategy-example-link" disabled={pending || saving} onClick={() => changePrompt('每天观察自选股，找出放量上涨的股票')}>自选股放量上涨</button></div>}

        {draft?.result?.questions?.map((question, i) => <p className="mt-4 text-sm" key={i}>{question}</p>)}
        {draft && ['clarification', 'failed'].includes(draft.status) && <p className="text-xs text-muted-foreground">补充描述后重新生成。</p>}
        {error && <p role="alert" className="error mt-4">{error}</p>}
      </section>
      <section className="feature-section editor-preview-panel">
        <div className="editor-section-heading"><span className="step-number">02</span><div><h2>检查与启用</h2><p>确认因子依据、数据覆盖和执行安排。</p></div></div>
        <div className="panel-label"><ScanLine size={14}/>策略预览</div>
        {draft?.status === 'ready' && draft.result?.definition ? <div className="strategy-preview">
          <strong>{draft.result.definition.name}</strong><p className="mt-3 text-muted-foreground">{universeText(draft.result.definition)} · 日线 · {draft.result.definition.adjust === 'raw' ? '不复权' : '前复权'}</p>
          <p>{draft.result.explanation}</p>
          <FactorPreview definition={draft.result.definition} result={draft.result}/>
          {!!draft.result.definition.assumptions?.length && <div className="mt-4 border-t border-border pt-3"><span className="text-xs text-muted-foreground">采用的默认参数</span><ul className="strategy-assumptions mt-2">{draft.result.definition.assumptions.map((item, i) => <li key={i}>{item}</li>)}</ul></div>}
        </div> : <div className="preview-empty"><ScanLine size={26} strokeWidth={1}/><h3>{pending ? '正在研究市场' : '等待生成策略'}</h3><p>{pending ? '正在调查市场、设计因子并检查历史…' : '左侧描述想法后，这里会展示因子、执行条件与数据依据。'}</p><div className="preview-stages"><span>市场调查</span><span>因子设计</span><span>数据试算</span></div></div>}
        <div className="panel-label schedule-label"><CalendarClock size={14}/>执行安排</div><div className="strategy-schedule-summary"><span>{tradingOnly ? '交易日' : '每天'} {clock} · 站内{email ? ' / 邮件' : ''} · {mode === 'always' ? '每次完成通知' : '仅条件满足通知'}</span><Button size="sm" variant="ghost" aria-expanded={settingsOpen} aria-controls="strategy-settings" onClick={() => setSettingsOpen(value => !value)}><SlidersHorizontal size={13}/>{settingsOpen ? '收起设置' : '调整设置'}</Button></div>
        {settingsOpen && <div id="strategy-settings" className="feature-fields">
          <label>执行时间（北京时间）<Input type="time" min="16:00" value={clock} onChange={e => setClock(e.target.value)}/></label>
          <label>执行日期<AppSelect variant="field" label="执行日期" value={tradingOnly ? 'trading' : 'daily'} onChange={v => setTradingOnly(v === 'trading')} options={[{value: 'trading', label: '仅交易日'}, {value: 'daily', label: '每天'}]}/></label>
          <label>通知条件<AppSelect variant="field" label="通知条件" value={mode} onChange={setMode} options={[{value: 'always', label: '每次完成'}, {value: 'triggered', label: '仅条件满足'}]}/></label>
          <div><span className="feature-label">通知渠道</span><p className="text-sm text-muted-foreground">站内消息</p><label className="check-label"><input type="checkbox" checked={email} onChange={e => setEmail(e.target.checked)} disabled={!profile?.mailAvailable || !profile?.emailVerified}/>邮件通知</label>
            {!profile?.emailVerified && <span className="text-xs text-muted-foreground">尚未绑定已验证邮箱，暂不可启用邮件通知</span>}
            {profile && !profile.mailAvailable && <p className="mt-2 text-xs text-muted-foreground">邮件服务尚未配置</p>}</div>
        </div>}

      </section>
    </div>
    <footer className="strategy-editor-footer"><div className="editor-generate"><Button disabled={pending || saving || prompt.trim().length < 5} onClick={() => void generate()}>{pending ? <LoaderCircle className="animate-spin"/> : <Sparkles size={14}/>}{pending ? '生成中…' : draft?.status === 'ready' ? '重新生成' : '生成策略'}</Button><span className="text-xs text-muted-foreground">调查市场、生成因子并试算，预览后确认</span></div><div className="editor-save-actions"><Button disabled={draft?.status !== 'ready' || saving} onClick={() => void save(true)}>{saving ? '保存中…' : '确认并启用'}</Button><Button variant="ghost" disabled={draft?.status !== 'ready' || saving} onClick={() => void save(false)}>保存草稿</Button></div></footer>
  </main>;
}
