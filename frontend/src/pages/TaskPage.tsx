import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Clock3,
  Copy,
  Download,
  ExternalLink,
  FileCheck2,
  GitCommitHorizontal,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Square,
  UserRoundCheck,
  UserRound,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import StatusBadge from "../components/StatusBadge";
import { formatDate, formatDuration, shortRepo, statusLabels } from "../format";
import type { PaperAnalysis, TaskDetail, TaskStatus } from "../types";

const activeStatuses = new Set<TaskStatus>([
  "QUEUED",
  "PREPARING",
  "RUNNING",
  "EVALUATING",
]);

const requirementStatusLabels: Record<string, string> = {
  unverified: "未核验",
  verified: "已核验",
  mismatch: "不一致",
  unclear: "待确认",
};

export default function TaskPage() {
  const { taskId = "" } = useParams();
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [report, setReport] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [logKind, setLogKind] = useState("RUN_LOG");
  const [paper, setPaper] = useState<PaperAnalysis | null>(null);
  const [paperError, setPaperError] = useState("");
  const [paperTextInput, setPaperTextInput] = useState("");

  const load = async () => {
    try {
      const detail = await api.task(taskId);
      setTask(detail);
      setError("");
      api
        .paper(taskId)
        .then(setPaper)
        .catch((reason) => {
          if (reason instanceof ApiError && reason.status === 404) {
            setPaper(null);
          } else {
            setPaperError(reason instanceof Error ? reason.message : "论文清单加载失败");
          }
        });
      if (detail.runs.length > 0 && ["SUCCEEDED", "FAILED", "NEEDS_HUMAN"].includes(detail.status)) {
        api.report(taskId).then(setReport).catch(() => setReport(""));
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "加载失败");
    }
  };

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, task && activeStatuses.has(task.status) ? 1200 : 5000);
    return () => window.clearInterval(timer);
  }, [taskId, task?.status]);

  const action = async (name: string, operation: () => Promise<TaskDetail>) => {
    setBusy(name);
    setError("");
    try {
      setTask(await operation());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "操作失败");
    } finally {
      setBusy("");
    }
  };

  const analyzePaper = async () => {
    if (!task) {
      return;
    }
    setBusy("paper");
    setPaperError("");
    try {
      const payload = paperTextInput.trim()
        ? { paper_text: paperTextInput.trim() }
        : task.paper_url
          ? { paper_url: task.paper_url }
          : null;
      if (!payload) {
        setPaperError("请提供论文地址或粘贴论文文本");
        return;
      }
      setPaper(await api.analyzePaper(task.id, payload));
    } catch (reason) {
      setPaperError(reason instanceof Error ? reason.message : "论文解析失败");
    } finally {
      setBusy("");
    }
  };

  const latest = task?.runs.at(-1);

  useEffect(() => {
    if (
      latest?.evidence.length &&
      !latest.evidence.some((item) => item.kind === logKind)
    ) {
      setLogKind(latest.evidence[0].kind);
    }
  }, [latest?.id, latest?.evidence.length, logKind]);

  const evidence = useMemo(() => {
    if (!latest) return [];
    return latest.evidence.filter((item) => item.kind === logKind);
  }, [latest, logKind]);

  if (!task) {
    return (
      <div className="page-stack">
        {error ? <div className="notice error">{error}</div> : <div className="panel loading-panel">正在加载任务...</div>}
      </div>
    );
  }

  const canCancel = !["SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"].includes(task.status);
  const canRetry = ["FAILED", "NEEDS_HUMAN"].includes(task.status);

  return (
    <div className="page-stack">
      <Link className="back-link" to="/tasks"><ArrowLeft size={15} /> 返回任务记录</Link>

      <section className="task-hero panel">
        <div className="task-hero-main">
          <div className="task-status-line">
            <StatusBadge status={task.status} />
            <span>{task.status_detail}</span>
          </div>
          <h2>{task.title}</h2>
          <div className="task-meta wide">
            <code>{shortRepo(task.repo_url)}</code>
            <span><GitCommitHorizontal size={14} /> {task.commit_sha || "HEAD"}</span>
            <span>
              <UserRound size={14} /> 发起人：
              {task.created_by_name || task.created_by_open_id || "未记录"}
            </span>
            <span><Clock3 size={14} /> {formatDate(task.created_at)}</span>
          </div>
        </div>
        <div className="task-actions">
          {task.status === "DRAFT" && (
            <button
              className="button primary"
              disabled={Boolean(busy)}
              onClick={() => void action("confirm", () => api.confirm(task.id))}
            >
              {busy === "confirm" ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
              确认并运行
            </button>
          )}
          {canRetry && (
            <button className="button secondary" onClick={() => void action("retry", () => api.retry(task.id))}>
              <RotateCcw size={16} /> 重新运行
            </button>
          )}
          {canRetry && <button className="button secondary" onClick={() => void action("escalate", () => api.escalate(task.id))}>
            <UserRoundCheck size={16} /> 转人工
          </button>}
          {canCancel && (
            <button className="button danger-ghost" onClick={() => void action("cancel", () => api.cancel(task.id))}>
              <Square size={15} /> 取消
            </button>
          )}
        </div>
      </section>

      {error && <div className="notice error">{error}</div>}

      {["SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"].includes(task.status) && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <span className="section-kicker">FEISHU ACCEPTANCE DOCUMENT</span>
              <h3>飞书验收文档</h3>
            </div>
            {task.acceptance_doc_status === "CREATED" ? (
              <span className="inline-result pass">已归档</span>
            ) : task.acceptance_doc_status === "FAILED" ? (
              <span className="inline-result fail">生成失败</span>
            ) : (
              <span className="inline-result">生成中</span>
            )}
          </div>
          <div className="plan-row">
            <span>文档状态</span>
            <strong>{task.acceptance_doc_status || "DISABLED"}</strong>
          </div>
          {task.acceptance_doc_created_at && (
            <div className="plan-row">
              <span>生成时间</span>
              <strong>{formatDate(task.acceptance_doc_created_at)}</strong>
            </div>
          )}
          {task.acceptance_doc_error && (
            <div className="notice error">{task.acceptance_doc_error}</div>
          )}
          <div className="task-actions">
            {task.acceptance_doc_url && (
              <a
                className="button primary"
                href={task.acceptance_doc_url}
                target="_blank"
                rel="noreferrer"
              >
                <FileCheck2 size={16} /> 打开飞书验收文档
                <ExternalLink size={15} />
              </a>
            )}
            {task.acceptance_doc_status !== "CREATED" && (
              <button
                className="button secondary"
                disabled={Boolean(busy)}
                onClick={() => void action("acceptance-doc", () => api.retryAcceptanceDoc(task.id))}
              >
                {busy === "acceptance-doc" ? (
                  <Loader2 className="spin" size={16} />
                ) : (
                  <RefreshCw size={16} />
                )}
                重新生成验收文档
              </button>
            )}
          </div>
        </section>
      )}

      <div className="detail-grid">
        <section className="panel timeline-panel">
          <div className="panel-heading">
            <div><span className="section-kicker">EXECUTION TRACE</span><h3>执行轨迹</h3></div>
            <span className="panel-count">{task.events.length} 个事件</span>
          </div>
          <div className="timeline">
            {task.events.slice().reverse().map((event) => (
              <div className="timeline-item" key={event.id}>
                <span className="timeline-dot" />
                <div>
                  <strong>{event.message}</strong>
                  <small>{formatDate(event.created_at)} {event.to_status ? `· ${event.to_status}` : ""}</small>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="panel plan-panel">
          <div className="panel-heading">
            <div><span className="section-kicker">PLAN & POLICY</span><h3>执行计划</h3></div>
          </div>
          <div className="plan-row"><span>运行命令</span><code>{task.run_command.join(" ") || "—"}</code></div>
          <div className="plan-row"><span>冒烟命令</span><code>{task.smoke_command.join(" ") || "自动语法检查"}</code></div>
          <div className="plan-row"><span>超时限制</span><strong>{task.timeout_seconds} 秒</strong></div>
          <div className="plan-row"><span>预期指标</span><strong>
            {Object.entries(task.expected_metrics).map(([key, value]) => `${key}=${value}`).join(" · ")}
          </strong></div>
          <div className="plan-row"><span>执行模式</span><strong>Local trusted runner</strong></div>
          <p className="policy-note">
            <AlertTriangle size={15} /> 本地执行器不是强安全沙箱，只用于受信任演示仓库。
          </p>
        </section>
      </div>

      <section className="panel paper-panel">
        <div className="panel-heading">
          <div>
            <span className="section-kicker">PAPER SPEC</span>
            <h3>论文要求清单</h3>
          </div>
          <div className="paper-panel-actions">
            {paper ? (
              <span className={`inline-result ${paper.generated_by === "llm" ? "pass" : ""}`}>
                {paper.generated_by === "llm" ? "大模型生成" : "规则回退"}
              </span>
            ) : (
              <button
                className="button secondary"
                disabled={busy === "paper"}
                onClick={() => void analyzePaper()}
              >
                {busy === "paper" ? <Loader2 className="spin" size={16} /> : <BookOpen size={16} />}
                解析论文
              </button>
            )}
          </div>
        </div>

        {paperError && <div className="notice error">{paperError}</div>}

        {!paper && !task.paper_url && (
          <label className="field-block">
            论文文本
            <textarea
              rows={6}
              placeholder="粘贴论文摘要或全文，将用于生成复现要求清单"
              value={paperTextInput}
              onChange={(event) => setPaperTextInput(event.target.value)}
            />
          </label>
        )}

        {paper && (
          <div className="paper-spec">
            <div className="paper-spec-summary">
              <strong>{paper.paper_title}</strong>
              <span>{paper.generated_at ? formatDate(paper.generated_at) : ""}</span>
            </div>
            <p className="muted">{paper.spec.objective}</p>

            {paper.spec.datasets.length > 0 && (
              <div className="paper-spec-group">
                <span className="muted-label">数据集</span>
                <ul>
                  {paper.spec.datasets.map((item) => (
                    <li key={item.name}>
                      <strong>{item.name}</strong>
                      <span>{item.notes || item.role}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="paper-spec-group">
              <span className="muted-label">要求</span>
              <div className="paper-requirements">
                {paper.spec.requirements.map((item) => (
                  <div className="paper-requirement" key={item.id}>
                    <div>
                      <code>{item.id}</code>
                      <span className="requirement-kind">{item.kind}</span>
                    </div>
                    <p>{item.claim}</p>
                    <small>
                      {requirementStatusLabels[item.status] ?? item.status}
                      {item.section ? ` · ${item.section}` : ""}
                    </small>
                  </div>
                ))}
              </div>
            </div>

            {paper.spec.metrics.length > 0 && (
              <div className="paper-spec-group">
                <span className="muted-label">指标</span>
                <div className="paper-metrics">
                  {paper.spec.metrics.map((item) => (
                    <span className="paper-metric-chip" key={item.name}>
                      {item.name}
                      {item.value != null ? ` = ${item.value}` : ""}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {paper.spec.assumptions.length > 0 && (
              <div className="paper-spec-group">
                <span className="muted-label">假设</span>
                <ul>
                  {paper.spec.assumptions.map((item, index) => (
                    <li key={`${item.text.slice(0, 12)}-${index}`}>{item.text}</li>
                  ))}
                </ul>
              </div>
            )}

            {paper.spec.risks.length > 0 && (
              <div className="paper-spec-group">
                <span className="muted-label">风险</span>
                <ul>
                  {paper.spec.risks.map((item, index) => (
                    <li key={`${item.slice(0, 12)}-${index}`}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </section>

      {latest && (
        <section className="panel run-panel">
          <div className="panel-heading">
            <div>
              <span className="section-kicker">LATEST RUN / ATTEMPT {latest.attempt}</span>
              <h3>执行证据</h3>
            </div>
            <div className={`run-outcome ${latest.exit_code === 0 ? "good" : "bad"}`}>
              {latest.exit_code === 0 ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
              exit {latest.exit_code ?? "—"} · {formatDuration(latest.duration_seconds)}
            </div>
          </div>

          <div className="run-summary-grid">
            <div><span>失败分类</span><strong>{latest.failure_category || "NONE"}</strong></div>
            <div><span>诊断模式</span><strong>{latest.diagnosis.mode || "rule-fallback"}</strong></div>
            <div><span>置信度</span><strong>{latest.confidence != null ? `${(latest.confidence * 100).toFixed(0)}%` : "—"}</strong></div>
            <div><span>状态</span><strong>{statusLabels[latest.state]}</strong></div>
          </div>

          <div className="diagnosis-box">
            <span className="muted-label">自动归因</span>
            <p>{latest.diagnosis.summary || "暂无诊断信息。"}</p>
            {(latest.diagnosis.suggestions ?? []).length > 0 && (
              <ul>{latest.diagnosis.suggestions!.map((item) => <li key={item}>{item}</li>)}</ul>
            )}
          </div>

          <div className="metric-table-wrap">
            <table className="data-table">
              <thead><tr><th>指标</th><th>论文值</th><th>复现值</th><th>允许误差</th><th>结论</th></tr></thead>
              <tbody>
                {latest.metrics.map((metric) => (
                  <tr key={metric.id}>
                    <td>{metric.name}</td>
                    <td>{metric.expected_value}</td>
                    <td>{metric.observed_value ?? "未检测到"}</td>
                    <td>±{metric.tolerance}</td>
                    <td><span className={`inline-result ${metric.passed ? "pass" : "fail"}`}>{metric.passed ? "通过" : "未通过"}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="log-header">
            <div>
              <span className="muted-label">执行证据</span>
              <select value={logKind} onChange={(event) => setLogKind(event.target.value)}>
                {[...new Set(latest.evidence.map((item) => item.kind))].map((kind) => (
                  <option key={kind} value={kind}>{kind}</option>
                ))}
              </select>
            </div>
            <button className="icon-text-button" onClick={() => void navigator.clipboard.writeText(evidence.map((item) => item.content).join("\n\n"))}>
              <Copy size={15} /> 复制
            </button>
          </div>
          <pre className="log-view">
            {evidence.length ? evidence.map((item) => item.content).join("\n\n") : "当前分类暂无日志。"}
          </pre>
        </section>
      )}

      {report && (
        <section className="panel report-panel">
          <div className="panel-heading">
            <div><span className="section-kicker">REPRODUCTION REPORT</span><h3>复现报告</h3></div>
            <a className="button secondary" href={`/api/tasks/${task.id}/report`} download>
              <Download size={16} /> 下载 Markdown
            </a>
          </div>
          <pre className="report-view">{report}</pre>
        </section>
      )}
    </div>
  );
}
