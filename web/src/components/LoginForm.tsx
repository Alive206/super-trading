import { useState, type FormEvent } from 'react'
import { errorMessage, login, register, type Session } from '../api'

interface Props {
  onLogin: (session: Session) => void
}

export function LoginForm({ onLogin }: Props) {
  const [isRegister, setIsRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (username.length < 3 || username.length > 32) {
      setError('用户名需为 3-32 个字符')
      return
    }
    if (password.length < 8 || password.length > 72) {
      setError('密码需为 8-72 个字符')
      return
    }

    setBusy(true)
    setError('')
    try {
      if (isRegister) {
        await register(username, password)
      }
      const res = await login(username, password)
      onLogin({ token: res.token, username: res.username })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  function toggleMode() {
    setIsRegister(!isRegister)
    setError('')
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={handleSubmit}>
        <h1>超级交易</h1>
        <h2>{isRegister ? '注册' : '登录'}</h2>
        <label>
          用户名
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
          />
        </label>
        <label>
          密码
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={isRegister ? 'new-password' : 'current-password'}
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" className="primary" disabled={busy}>
          {busy ? '处理中…' : isRegister ? '注册' : '登录'}
        </button>
        <button type="button" className="link" onClick={toggleMode}>
          {isRegister ? '已有账号？去登录' : '没有账号？去注册'}
        </button>
      </form>
    </div>
  )
}
