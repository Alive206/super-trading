import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '@/api';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { formatTime, listNotices, readAllNotices, readNotice } from '@/pages/strategies/lib';
import type { Notice } from '@/pages/strategies/type';

export default function NotificationsPage() {
  const [items, setItems] = useState<Notice[]>([]);
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    const load = () => listNotices(page, unread).then(value => {if (active) {setItems(value.items); setError('');}}).catch(err => {if (active) setError(errorMessage(err));}).finally(() => {if (active) setLoading(false);});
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
  return <main className="feature-page min-h-0 flex-1 overflow-y-auto"><header className="feature-header"><h1>消息</h1><span className="flex-1"/><Button variant={unread ? 'outline' : 'ghost'} size="sm" onClick={() => {setUnread(!unread); setPage(1);}}>{unread ? '仅未读' : '全部消息'}</Button><Button size="sm" variant="ghost" disabled={busy || !items.some(item => !item.read_at)} onClick={() => void allRead()}>当前页全部已读</Button></header>
    {error && <p className="error feature-section" role="alert">{error}</p>}
    {items.map(item => <Link key={item.id} className={cn('notice-row', !item.read_at && 'unread')} to={`/strategies/${item.strategy_id}/runs/${item.execution_id}`} onClick={() => void mark(item.id)}><div className="flex items-center justify-between gap-4"><strong className="font-medium">{item.title}</strong><time className="text-xs text-muted-foreground">{formatTime(item.created_at)}</time></div><p className="mt-3 mb-0 text-sm text-muted-foreground">{item.summary}</p></Link>)}
    {!items.length && <div className="feature-empty">{loading ? '加载中…' : unread ? '没有未读消息' : '暂无消息'}</div>}
    <div className="flex justify-center gap-4 p-5"><Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>上一页</Button><Button size="sm" variant="ghost" disabled={items.length < 20} onClick={() => setPage(p => p + 1)}>下一页</Button></div>
  </main>;
}
