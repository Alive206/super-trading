import { useEffect, useState } from 'react'
import { UNAUTHORIZED_EVENT, clearSession, loadSession, saveSession, type Session } from './api'
import { LoginForm } from './components/LoginForm'
import { MainScreen } from './components/MainScreen'

export default function App() {
  const [session, setSession] = useState<Session | null>(loadSession)

  useEffect(() => {
    const onUnauthorized = () => setSession(null)
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [])

  function handleLogin(next: Session) {
    saveSession(next)
    setSession(next)
  }

  function handleLogout() {
    clearSession()
    setSession(null)
  }

  if (!session) {
    return <LoginForm onLogin={handleLogin} />
  }
  return <MainScreen username={session.username} onLogout={handleLogout} />
}
