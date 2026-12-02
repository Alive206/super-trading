import { useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage, request } from '@/api';
import { Button } from '@/components/ui/button';

export default function VerifyEmailPage() {
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') || '');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function verify() {
    if (busy) return; setBusy(true); setError('');
    try {const result = await request<{message: string}>('POST', '/account/auth/email/verify', {token}); setMessage(result.message); window.history.replaceState(null, '', window.location.pathname);}
    catch (err) {setError(errorMessage(err));} finally {setBusy(false);}
  }
  return <main className="auth-page"><section className="auth-card"><h1 className="text-lg">验证邮箱</h1>{message ? <p role="status">{message}</p> : <><p className="text-muted-foreground">确认将此邮箱绑定到你的账号。</p><Button disabled={!token || busy} onClick={() => void verify()}>{busy ? '验证中…' : '确认验证'}</Button></>}{error && <p className="error mt-4" role="alert">{error}</p>}<Link className="block mt-6 text-sm underline" to="/login">返回登录</Link></section></main>;
}
