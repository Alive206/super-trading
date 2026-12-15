import { useRef, useState, type FormEvent } from "react";
import { ArrowRight, CircleAlert, LoaderCircle, LockKeyhole, UserRound, Mail } from "lucide-react";
import { errorMessage, login, register, type Session } from "@/api";
import { Button } from "@/components/ui/button";
import { AuthField } from "./components/AuthField";

interface Props {
  onLogin: (session: Session) => void;
}

export function LoginForm({ onLogin }: Props) {
  const [isRegister, setIsRegister] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [fieldErrors, setFieldErrors] = useState<{ username?: string; password?: string; email?: string }>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const usernameRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting.current) return;
    const name = username.trim();
    const errors: typeof fieldErrors = {};
    if (!name || (isRegister ? name.length < 3 || name.length > 32 || name.includes('@') : name.length > 254)) {
      errors.username = isRegister ? "用户名需为 3–32 个字符，不能包含 @" : "请输入用户名或邮箱";
    }
    if (isRegister && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) errors.email = '请填写有效邮箱，完成验证后才能登录';
    if (password.length < 8 || password.length > 72) {
      errors.password = password ? "密码需为 8–72 个字符" : "请输入密码";
    }
    setFieldErrors(errors);
    setError("");
    setNotice("");
    if (errors.username || errors.password || errors.email) {
      (errors.username ? usernameRef : errors.email ? emailRef : passwordRef).current?.focus();
      return;
    }

    submitting.current = true;
    setBusy(true);
    try {
      if (isRegister) {
        await register(name, password, email.trim());
        setNotice("验证邮件已加入发送队列，请查收并在30分钟内打开链接完成验证，验证后才能登录。未收到邮件可在60秒后使用相同信息重新提交。");
        return;
      }
      const res = await login(name, password);
      onLogin({ token: res.token, username: res.username });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  function toggleMode() {
    setIsRegister(!isRegister);
    setNotice("");
    setPassword("");
    setFieldErrors({});
    setError("");
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <header className="auth-brand">
          <div>
            <h1 id="auth-title">超级交易</h1>
            <p>{isRegister ? "邮箱验证注册" : "账号登录"}</p>
          </div>
        </header>
        <form className="auth-form" onSubmit={handleSubmit} noValidate aria-busy={busy}>
          <AuthField
            ref={usernameRef}
            label={isRegister ? "用户名" : "用户名或邮箱"}
            icon={UserRound}
            name="username"
            value={username}
            onChange={(event) => {
              setUsername(event.target.value);
              setFieldErrors((current) => ({ ...current, username: undefined }));
              setError("");
            }}
            placeholder={isRegister ? "3–32 个字符" : "请输入用户名或已验证邮箱"}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            disabled={busy}
            error={fieldErrors.username}
          />
          {isRegister && <AuthField ref={emailRef} label="邮箱" required icon={Mail} name="email" type="email" value={email} onChange={event => {setEmail(event.target.value); setFieldErrors(current => ({...current, email: undefined}));}} placeholder="用于邮箱登录和邮件通知，需验证" autoComplete="email" disabled={busy} error={fieldErrors.email}/>}
          <AuthField
            key={isRegister ? "register-password" : "login-password"}
            ref={passwordRef}
            label="密码"
            icon={LockKeyhole}
            name="password"
            type="password"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              setFieldErrors((current) => ({ ...current, password: undefined }));
              setError("");
            }}
            placeholder={isRegister ? "设置 8–72 位密码" : "请输入密码"}
            autoComplete={isRegister ? "new-password" : "current-password"}
            required
            disabled={busy}
            error={fieldErrors.password}
          />
          {notice && <p className="text-sm text-muted-foreground" role="status">{notice}</p>}
          {error && (
            <div className="auth-error" role="alert">
              <CircleAlert size={16} aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}
          <Button className="auth-submit group" type="submit" disabled={busy}>
            {busy && <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden="true" />}
            {busy ? (isRegister ? "正在创建账号…" : "正在登录…") : (isRegister ? "发送验证邮件" : "登录")}
            {!busy && <ArrowRight className="transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none" aria-hidden="true" />}
          </Button>
        </form>
        <div className="auth-switch">
          <span>{isRegister ? "已有账号？" : "还没有账号？"}</span>
          <Button variant="link" onClick={toggleMode} disabled={busy}>
            {isRegister ? "直接登录" : "立即注册"}
          </Button>
        </div>
      </section>
    </main>
  );
}
