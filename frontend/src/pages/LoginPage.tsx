import { ArrowRight, FlaskConical, ShieldCheck, Sparkles } from "lucide-react";

export default function LoginPage({
  error = "",
  mode = "feishu",
}: {
  error?: string;
  mode?: "disabled" | "token" | "feishu";
}) {
  const destination = `${window.location.pathname}${window.location.search}`;
  const loginUrl = `/api/auth/feishu/start?return_to=${encodeURIComponent(destination)}`;

  return (
    <main className="login-shell">
      <section className="login-visual">
        <div className="login-brand">
          <span className="login-mark"><FlaskConical size={25} /></span>
          <div><strong>复证</strong><small>REPRODUTY</small></div>
        </div>
        <div className="login-message">
          <span className="section-kicker">RESEARCH REPRODUCTION OPERATIONS</span>
          <h1>把复现过程，<br />变成可验证的科研资产。</h1>
          <p>代码、环境、日志、指标和诊断证据统一归档，让每一项研究结论都有迹可循。</p>
        </div>
        <div className="login-proof">
          <span><ShieldCheck size={16} /> 飞书租户内访问</span>
          <span><Sparkles size={16} /> LangGraph + DeepSeek</span>
        </div>
      </section>
      <section className="login-card-wrap">
        <div className="login-card">
          <span className="login-eyebrow">TEAM ACCESS</span>
          <h2>科研复刻Agent</h2>
          <p>使用课题组所属的飞书账号登录。系统会验证租户身份并建立安全会话。</p>
          {error && <div className="notice error" role="alert">{error}</div>}
          {mode === "feishu" ? (
            <>
              <a className="login-button" href={loginUrl}>
                使用飞书登录
                <ArrowRight size={17} />
              </a>
              <small>登录后可在飞书工作台内直接打开本应用。</small>
            </>
          ) : (
            <small>当前部署使用访问令牌，请从飞书卡片中的工作台链接进入。</small>
          )}
        </div>
      </section>
    </main>
  );
}
