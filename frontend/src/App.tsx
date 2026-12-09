import { useEffect, useState } from "react";
import {
  Activity,
  Bot,
  Boxes,
  ChevronRight,
  ClipboardPlus,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import { NavLink, Route, Routes } from "react-router-dom";
import { ApiError, api } from "./api";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import NewTaskPage from "./pages/NewTaskPage";
import TaskPage from "./pages/TaskPage";

const navItems = [
  { to: "/", label: "运行总览", icon: LayoutDashboard, end: true },
  { to: "/new", label: "新建复现", icon: ClipboardPlus },
  { to: "/tasks", label: "任务记录", icon: Boxes },
];

export default function App() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [llmMode, setLlmMode] = useState("checking");
  const [authMode, setAuthMode] = useState<"disabled" | "token" | "feishu">("feishu");
  const [authState, setAuthState] = useState<"loading" | "ready" | "required" | "error">("loading");
  const [userName, setUserName] = useState("");
  const [authError, setAuthError] = useState("");

  useEffect(() => {
    const initialize = async () => {
      try {
        const health = await api.health();
        setLlmMode(health.llm_mode);
        setAuthMode(health.auth_mode);
        const auth = await api.me();
        setUserName(auth.user?.name || "本地用户");
        setAuthState("ready");
      } catch (reason) {
        if (reason instanceof ApiError && [401, 403].includes(reason.status)) {
          setAuthState("required");
          setAuthError(reason.message);
        } else {
          setLlmMode("offline");
          setAuthState("error");
          setAuthError(reason instanceof Error ? reason.message : "无法连接服务");
        }
      }
    };
    void initialize();
  }, []);

  if (authState === "loading") {
    return <div className="app-loading"><span className="loading-orbit" />正在建立安全会话</div>;
  }
  if (authState === "required" || authState === "error") {
    return <LoginPage error={authError} mode={authMode} />;
  }

  const logout = async () => {
    try {
      await api.logout();
    } finally {
      window.location.assign("/");
    }
  };

  return (
    <div className="app-shell">
      <button
        className="mobile-menu icon-button"
        onClick={() => setSidebarOpen((value) => !value)}
        aria-label="切换导航"
      >
        {sidebarOpen ? <X size={20} /> : <Menu size={20} />}
      </button>
      <aside className={`sidebar ${sidebarOpen ? "is-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">
            <FlaskConical size={24} />
          </div>
          <div>
            <strong>复证</strong>
            <span>REPRODUTY</span>
          </div>
        </div>

        <nav className="nav-list">
          {navItems.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
            >
              <Icon size={18} />
              <span>{label}</span>
              <ChevronRight className="nav-arrow" size={15} />
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="system-chip">
            <span className={`status-dot ${llmMode === "deepseek" ? "live" : ""}`} />
            <div>
              <span>{llmMode === "deepseek" ? "DeepSeek 在线" : "规则回退模式"}</span>
              <small>{llmMode === "deepseek" ? "智能归因已启用" : "配置 API Key 后自动升级"}</small>
            </div>
          </div>
          <div className="trust-note">
            <ShieldCheck size={16} />
            <span>本地可信执行器</span>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <p className="eyebrow">RESEARCH REPRODUCTION OPERATIONS</p>
            <h1>科研复现值班台</h1>
          </div>
          <div className="topbar-signals">
            {userName && <span className="user-pill">{userName}</span>}
            <span><Bot size={15} /> 飞书入口</span>
            <span><Activity size={15} /> 任务实时刷新</span>
            {authMode === "feishu" && (
              <button className="signal-button" onClick={() => void logout()}>
                <LogOut size={15} /> 退出
              </button>
            )}
          </div>
        </header>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/new" element={<NewTaskPage />} />
          <Route path="/tasks" element={<DashboardPage compact />} />
          <Route path="/tasks/:taskId" element={<TaskPage />} />
        </Routes>
      </main>
    </div>
  );
}
