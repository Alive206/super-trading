import { useEffect, useState } from 'react';
import { Bell, CheckCheck, ChevronRight, FileText, Inbox } from 'lucide-react';
import { Link } from 'react-router-dom';
import { errorMessage } from '@/api';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { formatTime, listNotices, readAllNotices, readNotice } from '@/pages/strategies/lib';
import type { Notice } from '@/pages/strategies/type';

export default function NotificationsPage() {
  const [unreadCount, setUnreadCount] = useState(0);
  const [total, setTotal] = useState(0);
  const [items, setItems] = useState<Notice[]>([]);
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    const load = () => listNotices(page, unread).then(value => {if (active) {setItems(value.items); setUnreadCount(value.unreadCount); setTotal(value.total); setError('');}}).catch(err => {if (active) setError(errorMessage(err));}).finally(() => {if (active) setLoading(false);});
    void load(); const timer = setInterval(() => void load(), 15000);
    const update = () => void load(); window.addEventListener('st-notifications-updated', update);
    return () => {active = false; clearInterval(timer); window.removeEventListener('st-notifications-updated', update);};
  }, [page, unread, revision]);
  async function allRead() {
    if (busy) return; setBusy(true);
    try { await readAllNotices(Math.max(0, ...items.map(item => item.id))); refresh(n => n + 1); window.dispatchEvent(new Event('st-notifications-updated')); }
    catch (err) {setError(errorMessage(err));} finally {setBusy(false);}
  }
  async function mark(id: number) { try {await readNotice(id); window.dispatchEvent(new Event('st-notifications-updated'));} catch (err) {setError(errorMessage(err));} }
  return <main className="feature-page notification-page min-h-0 flex-1 flex flex-col">
    <header className="feature-header"><Bell size={16} className="text-muted-foreground"/><h1>消息中心</h1><span className="workspace-caption">策略动态与研究报告</span><span className="flex-1"/><Button size="sm" variant="ghost" disabled={busy || !items.some(item => !item.read_at)} onClick={() => void allRead()}><CheckCheck size={14}/>当前页标为已读</Button></header>
    <div className="inbox-toolbar"><div className="workspace-tabs"><button className={cn(!unread && 'active')} onClick={() => {setUnread(false); setPage(1);}}>全部消息 <span>{total}</span></button><button className={cn(unread && 'active')} onClick={() => {setUnread(true); setPage(1);}}>未读 <span>{unreadCount}</span></button></div><span className="text-xs text-muted-foreground">策略执行后自动通知</span></div>
    {error && <p className="error feature-section" role="alert">{error}</p>}
    <div className="inbox-scroll">
      <div className="inbox-column-head"><span>策略与内容</span><span>时间 / 操作</span></div>
      {items.map(item => <Link key={item.id} className={cn('notice-row', !item.read_at && 'unread')} to={`/strategies/${item.strategy_id}/runs/${item.execution_id}`} onClick={() => void mark(item.id)}>
        <span className="notice-icon"><FileText size={17} strokeWidth={1.4}/>{!item.read_at && <i/>}</span>
        <div className="notice-body"><div className="notice-title"><strong>{item.title}</strong><span className="notice-kind">策略报告</span>{!item.read_at && <span className="notice-unread-label">未读</span>}</div><p>{item.summary}</p><span className="notice-open">查看研究报告 <ChevronRight size={12}/></span></div>
        <time>{formatTime(item.created_at)}</time><ChevronRight size={15} className="notice-chevron"/>
      </Link>)}
      {!items.length && <div className="inbox-empty"><Inbox size={32} strokeWidth={1}/><h2>{loading ? '正在加载消息' : unread ? '未读消息已清空' : '暂时没有消息'}</h2><p>策略运行完成后，研究结果会出现在这里。</p></div>}
    </div>
    <footer className="inbox-footer"><span>第 {page} 页 · 当前显示 {items.length} 条</span><div className="flex gap-2"><Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>上一页</Button><Button size="sm" variant="ghost" disabled={items.length < 20} onClick={() => setPage(p => p + 1)}>下一页</Button></div></footer>
  </main>;
}
