import { useEffect, useState } from 'react';
import { errorMessage, request } from '@/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { Profile } from '@/pages/strategies/type';

export function EmailSettings() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {let active = true; request<Profile>('GET', '/account/profile').then(value => {if (active) {setProfile(value); setEmail(value.pendingEmail || value.email);}}).catch(err => {if (active) setError(errorMessage(err));}); return () => {active = false;};}, []);
  async function submit(resend: boolean) {
    if (busy) return; setBusy(true); setError(''); setMessage('');
    try {
      const result = await request<{message: string}>(resend ? 'POST' : 'PUT', `/account/profile/email${resend ? '/resend' : ''}`, resend ? undefined : {email, password});
      setPassword(''); setMessage(result.message); setProfile(await request<Profile>('GET', '/account/profile'));
    } catch (err) {setError(errorMessage(err));} finally {setBusy(false);}
  }
  return <section className="email-settings"><h2 className="text-base font-medium">账号与邮箱</h2>
    <p className="text-sm text-muted-foreground">{profile?.emailVerified ? `已验证：${profile.email}` : '尚未绑定已验证邮箱'}</p>
    {profile?.pendingEmail && <p className="text-sm text-muted-foreground">待验证：{profile.pendingEmail}</p>}
    {profile && !profile.mailAvailable && <p className="text-sm text-muted-foreground">邮件服务尚未配置</p>}
    <form className="feature-fields" onSubmit={event => {event.preventDefault(); void submit(false);}}>
      <label>邮箱<Input type="email" value={email} maxLength={254} onChange={e => setEmail(e.target.value)} required disabled={busy}/></label>
      <label>当前密码<Input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required disabled={busy}/></label>
      <div className="flex flex-wrap gap-3"><Button type="submit" disabled={busy || !profile?.mailAvailable}>{busy ? '提交中…' : '发送验证邮件'}</Button>{profile?.pendingEmail && <Button type="button" variant="outline" disabled={busy} onClick={() => void submit(true)}>重新发送</Button>}</div>
    </form>
    {message && <p role="status" className="mt-4 text-sm">{message}</p>}{error && <p role="alert" className="error mt-4">{error}</p>}
  </section>;
}
