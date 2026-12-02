import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell } from 'lucide-react';
import { getAuthToken } from '@/utils/auth';
import { listNotices } from '@/pages/strategies/lib';

export function NotificationLink() {
  const [count, setCount] = useState(0);
  useEffect(() => {
    let active = true;
    let cursor = 0;
    const abort = new AbortController();
    const refresh = () => listNotices().then(value => {if (active) setCount(value.unreadCount);}).catch(() => undefined);
    const delay = () => new Promise<void>(resolve => {const t = window.setTimeout(resolve, 5000); abort.signal.addEventListener('abort', () => {clearTimeout(t); resolve();}, {once: true});});
    async function stream() {
      while (active) {
        try {
          const base = (import.meta.env.VITE_BASE_URL || '/v1').replace(/\/$/, '');
          const headers: Record<string, string> = {Authorization: `Bearer ${getAuthToken()}`};
          if (cursor) headers['Last-Event-ID'] = String(cursor);
          const response = await fetch(`${base}/agent/notifications/events`, {headers, signal: abort.signal});
          if (!response.ok || !response.body) throw new Error('stream unavailable');
          const reader = response.body.getReader(), decoder = new TextDecoder();
          let buffer = '';
          while (active) {
            const {done, value} = await reader.read(); if (done) break;
            buffer += decoder.decode(value, {stream: true}).replace(/\r\n/g, '\n');
            let split: number;
            while ((split = buffer.indexOf('\n\n')) >= 0) {
              const frame = buffer.slice(0, split); buffer = buffer.slice(split + 2);
              const id = /^id: (\d+)$/m.exec(frame);
              if (id && Number(id[1]) > cursor) {cursor = Number(id[1]); void refresh(); window.dispatchEvent(new Event('st-notifications-updated'));}
            }
          }
        } catch { /* List polling keeps unread state current while the stream reconnects. */ }
        if (active) await delay();
      }
    }
    void refresh(); void stream();
    const timer = setInterval(() => void refresh(), 30000);
    const onUpdate = () => void refresh(); window.addEventListener('st-notifications-updated', onUpdate);
    return () => {active = false; abort.abort(); clearInterval(timer); window.removeEventListener('st-notifications-updated', onUpdate);};
  }, []);
  return <Link to="/notifications" aria-label={`消息${count ? `，${count}条未读` : ''}`} className="home-button relative mt-2"><Bell/>{count > 0 && <span className="notice-count">{count > 99 ? '99+' : count}</span>}</Link>;
}
