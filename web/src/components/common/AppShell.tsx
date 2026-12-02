import { Home, ArrowLeft, ListChecks } from "lucide-react";
import { NotificationLink } from "./NotificationLink";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { AppMenu } from "./AppMenu";
import { IconButton } from "./IconButton";

export function AppShell({
  username,
  onLogout,
}: {
  username: string;
  onLogout: () => void;
}) {
  const navigate = useNavigate(),
    location = useLocation();
  const home = "/home";
  return (
    <div className="workspace flex h-dvh min-h-0 overflow-x-auto overflow-y-hidden bg-background text-foreground">
      <nav
        className="activity-rail flex shrink-0 flex-col items-center border-r border-border"
        aria-label="主导航"
      >
        <Link to={home} aria-label="首页" className="home-button">
          <Home />
        </Link>
        <Link to="/strategies" aria-label="策略" className="home-button mt-2"><ListChecks/></Link>
        <NotificationLink/>
        <span className="flex-1" />
        <AppMenu
          label="用户菜单"
          trigger={
            <button className="avatar-button" aria-label="用户菜单">
              <img src="/avatar.png" alt={username} />
            </button>
          }
          items={[
            {
              label: username,
              onSelect: () => navigate("/settings"),
            },
            {
              label: "设置",
              onSelect: () => navigate("/settings"),
            },
            {
              label: "退出登录",
              onSelect: onLogout,
              separator: true,
            },
          ]}
        />
      </nav>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {location.pathname.endsWith("/settings") && (
          <div className="settings-top flex items-center border-b border-border">
            <IconButton label="返回工作台" onClick={() => navigate(home)}>
              <ArrowLeft />
            </IconButton>
            <span>设置</span>
          </div>
        )}
        <Outlet />
      </div>
    </div>
  );
}
