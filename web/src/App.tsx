import { lazy, Suspense, useEffect, useState } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import {
  UNAUTHORIZED_EVENT,
  clearSession,
  loadSession,
  saveSession,
  type Session,
} from "./api";
import { LoginForm } from "./pages/login";
import { AppShell } from "./components/common/AppShell";
import { TooltipProvider } from "./components/ui/tooltip";
const HomePage = lazy(() => import("./pages/home"));
const SettingsPage = lazy(() => import("./pages/settings"));

function AppRoutes() {
  const [session, setSession] = useState<Session | null>(loadSession);

  const navigate = useNavigate();
  useEffect(() => {
    const onUnauthorized = () => {
      setSession(null);
      navigate("/login", { replace: true });
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [navigate]);

  function handleLogin(next: Session) {
    saveSession(next);
    setSession(next);
    navigate("/home", { replace: true });
  }

  function handleLogout() {
    clearSession();
    setSession(null);
    localStorage.removeItem("st_agent_conversation");
    navigate("/login");
  }

  return (
    <Routes>
      <Route
        path="/login"
        element={
          session ? (
            <Navigate to="/home" replace />
          ) : (
            <LoginForm onLogin={handleLogin} />
          )
        }
      />
      <Route
        element={
          session ? (
            <AppShell username={session.username} onLogout={handleLogout} />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      >
        <Route path="/home" element={<HomePage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route
        path="*"
        element={<Navigate to={session ? "/home" : "/login"} replace />}
      />
    </Routes>
  );
}
export default function App() {
  return (
    <BrowserRouter>
      <TooltipProvider delayDuration={250}>
        <Suspense fallback={<div className="flex h-dvh items-center justify-center text-muted-foreground">加载中…</div>}><AppRoutes /></Suspense>
      </TooltipProvider>
    </BrowserRouter>
  );
}
