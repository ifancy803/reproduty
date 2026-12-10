import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  Cpu,
  RefreshCw,
  UserRound,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import EmptyState from "../components/EmptyState";
import StatusBadge from "../components/StatusBadge";
import { formatDate, formatDuration, shortRepo } from "../format";
import type { OverviewData, TaskSummary } from "../types";

const COLORS = ["#36d399", "#f4bf4f", "#fb7185", "#60a5fa", "#a78bfa"];

export default function DashboardPage({ compact = false }: { compact?: boolean }) {
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [overviewData, taskData] = await Promise.all([api.overview(), api.tasks()]);
      setOverview(overviewData);
      setTasks(taskData);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "加载失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, []);

  const successCount = overview?.counts.SUCCEEDED ?? 0;
  const humanCount =
    (overview?.counts.NEEDS_HUMAN ?? 0) + (overview?.counts.FAILED ?? 0);
  const activeCount = ["QUEUED", "PREPARING", "RUNNING", "EVALUATING"].reduce(
    (total, status) => total + (overview?.counts[status] ?? 0),
    0,
  );

  const statusData = useMemo(
    () =>
      Object.entries(overview?.counts ?? {})
        .filter(([, value]) => value > 0)
        .map(([name, value]) => ({ name, value })),
    [overview],
  );
  const totalSegments = statusData.reduce((total, item) => total + item.value, 0);

  return (
    <div className="page-stack">
      <section className="hero-panel">
        <div className="hero-copy">
          <span className="section-kicker">OPERATIONS OVERVIEW</span>
          <h2>让每一次复现都有证据</h2>
          <p>
            从代码版本、训练日志到论文指标，自动完成执行、比对、归因与人工接管。
          </p>
          <div className="hero-command">
            <span>飞书快捷指令</span>
            <code>/help</code>
            <small>训练实验 · 推理评测 · 数据分析 · 公开论文代码</small>
          </div>
        </div>
        <div className="hero-actions">
          <button className="button secondary" onClick={() => void load()} disabled={loading}>
            <RefreshCw size={16} className={loading ? "spin" : ""} />
            刷新
          </button>
          <Link className="button secondary" to="/tasks">查看任务</Link>
          <Link className="button primary" to="/new">
            新建复现任务
            <ArrowUpRight size={16} />
          </Link>
        </div>
      </section>

      {error && <div className="notice error">{error}</div>}

      {!compact && (
        <section className="metric-grid">
          <MetricCard
            icon={<Cpu size={20} />}
            label="累计任务"
            value={overview?.total ?? 0}
            detail="全部复现记录"
          />
          <MetricCard
            icon={<CheckCircle2 size={20} />}
            label="成功复现"
            value={successCount}
            detail="指标满足容差"
            tone="success"
          />
          <MetricCard
            icon={<Clock3 size={20} />}
            label="运行中"
            value={activeCount}
            detail="队列与执行阶段"
            tone="info"
          />
          <MetricCard
            icon={<AlertTriangle size={20} />}
            label="需要关注"
            value={humanCount}
            detail={`平均耗时 ${formatDuration(overview?.average_duration_seconds)}`}
            tone="warning"
          />
        </section>
      )}

      <div className={`dashboard-grid ${compact ? "single" : ""}`}>
        <section className="panel task-panel">
          <div className="panel-heading">
            <div>
              <span className="section-kicker">TASK STREAM</span>
              <h3>{compact ? "全部任务记录" : "最近复现任务"}</h3>
            </div>
            <Link className="text-link" to="/new">发起复现 <ArrowUpRight size={14} /></Link>
          </div>
          {tasks.length === 0 ? (
            <EmptyState
              title="还没有复现任务"
              detail="新建一个演示任务，或在飞书中发送 /demo success。"
            />
          ) : (
            <div className="task-list">
              {tasks.slice(0, compact ? 100 : 7).map((task) => (
                <Link className="task-row" key={task.id} to={`/tasks/${task.id}`}>
                  <div className="task-main">
                    <div className="task-title-line">
                      <strong>{task.title}</strong>
                      <StatusBadge status={task.status} />
                    </div>
                    <div className="task-meta">
                      <code>{shortRepo(task.repo_url)}</code>
                      <span>
                        <UserRound size={13} />
                        {task.created_by_name || task.created_by_open_id || "未记录发起人"}
                      </span>
                      <span>{formatDate(task.created_at)}</span>
                      <span>{task.fixture_key ? "演示仓库" : "公开仓库"}</span>
                      <span>
                        {task.acceptance_doc_url
                          ? "验收文档已归档"
                          : task.acceptance_doc_status === "FAILED"
                            ? "验收文档失败"
                            : "验收文档待生成"}
                      </span>
                    </div>
                  </div>
                  <div className="task-score">
                    <span>任务编号</span>
                    <code>{task.id.slice(-8)}</code>
                  </div>
                  <ArrowUpRight className="row-arrow" size={18} />
                </Link>
              ))}
            </div>
          )}
        </section>

        {!compact && (
          <section className="panel side-panel">
            <div className="panel-heading">
              <div>
                <span className="section-kicker">QUALITY SIGNAL</span>
                <h3>任务分布</h3>
              </div>
            </div>
            {statusData.length === 0 ? (
              <EmptyState title="暂无统计" detail="执行任务后将在此显示状态分布。" />
            ) : (
              <>
                <div className="chart-wrap">
                  <div className="status-total">
                    <strong>{overview?.total ?? 0}</strong>
                    <span>任务总数</span>
                  </div>
                  <div className="status-stack-bar">
                    {statusData.map((item, index) => (
                      <i
                        key={item.name}
                        style={{
                          background: COLORS[index % COLORS.length],
                          flexBasis: `${(item.value / Math.max(totalSegments, 1)) * 100}%`,
                        }}
                      />
                    ))}
                  </div>
                  <div className="status-legend">
                    {statusData.map((item, index) => (
                      <div key={item.name}>
                        <i style={{ background: COLORS[index % COLORS.length] }} />
                        <span>{item.name}</span>
                        <strong>{item.value}</strong>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="failure-list">
                  <span className="muted-label">主要失败类型</span>
                  {(overview?.failure_categories ?? []).length === 0 ? (
                    <p className="muted">暂无失败记录</p>
                  ) : (
                    overview!.failure_categories.slice(0, 4).map((item, index) => (
                      <div className="failure-item" key={item.failure_category}>
                        <span className="failure-index">{String(index + 1).padStart(2, "0")}</span>
                        <span>{item.failure_category}</span>
                        <strong>{item.count}</strong>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </section>
        )}
      </div>
    </div>
  );
}

function MetricCard({
  icon,
  label,
  value,
  detail,
  tone = "default",
}: {
  icon: React.ReactNode;
  label: string;
  value: number;
  detail: string;
  tone?: string;
}) {
  return (
    <article className={`metric-card tone-${tone}`}>
      <div className="metric-icon">{icon}</div>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}
