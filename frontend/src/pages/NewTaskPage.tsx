import { useEffect, useState } from "react";
import { ArrowRight, Check, FlaskConical, GitBranch, Loader2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Fixture } from "../types";

type Mode = "demo" | "repository";

export default function NewTaskPage() {
  const navigate = useNavigate();
  const [fixtures, setFixtures] = useState<Fixture[]>([]);
  const [mode, setMode] = useState<Mode>("demo");
  const [selected, setSelected] = useState<Fixture["key"]>("success");
  const [title, setTitle] = useState("成功复现：指标在容差内");
  const [repoUrl, setRepoUrl] = useState("");
  const [paperUrl, setPaperUrl] = useState("");
  const [commitSha, setCommitSha] = useState("");
  const [metricName, setMetricName] = useState("accuracy");
  const [expectedMetric, setExpectedMetric] = useState("0.93");
  const [tolerance, setTolerance] = useState("0.01");
  const [setupCommands, setSetupCommands] = useState("");
  const [command, setCommand] = useState("{python} main.py");
  const [smokeCommand, setSmokeCommand] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.fixtures().then(setFixtures).catch((reason) => setError(reason.message));
  }, []);

  const selectFixture = (fixture: Fixture) => {
    setSelected(fixture.key);
    setTitle(fixture.title);
  };

  const submit = async () => {
    setSubmitting(true);
    setError("");
    try {
      const payload =
        mode === "demo"
          ? { title, fixture_key: selected }
          : {
              title,
              repo_url: repoUrl,
              paper_url: paperUrl || null,
              commit_sha: commitSha || null,
              expected_metrics: { [metricName]: Number(expectedMetric) },
              metric_tolerances: { [metricName]: Number(tolerance) },
              setup_commands: setupCommands
                .split(/\r?\n/)
                .map((line) => line.trim())
                .filter(Boolean)
                .map((line) => line.split(/\s+/)),
              run_command: command.trim().split(/\s+/),
              smoke_command: smokeCommand
                .trim()
                .split(/\s+/)
                .filter(Boolean),
            };
      const task = await api.createTask(payload);
      navigate(`/tasks/${task.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建任务失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page-stack narrow-page">
      <section className="page-intro">
        <span className="section-kicker">NEW REPRODUCTION</span>
        <h2>创建复现任务</h2>
        <p>先选择执行计划。任务创建后仍需要在详情页确认，系统不会自动运行。</p>
      </section>

      <section className="panel form-panel">
        <div className="segmented">
          <button className={mode === "demo" ? "active" : ""} onClick={() => setMode("demo")}>
            <FlaskConical size={16} /> 演示样例
          </button>
          <button
            className={mode === "repository" ? "active" : ""}
            onClick={() => setMode("repository")}
          >
            <GitBranch size={16} /> 公开仓库
          </button>
        </div>

        {mode === "demo" ? (
          <div className="fixture-grid">
            {fixtures.map((fixture) => (
              <button
                key={fixture.key}
                className={`fixture-card ${selected === fixture.key ? "selected" : ""}`}
                onClick={() => selectFixture(fixture)}
              >
                <div className="fixture-heading">
                  <span>{fixture.key}</span>
                  {selected === fixture.key && <Check size={17} />}
                </div>
                <strong>{fixture.title}</strong>
                <p>{fixture.description}</p>
                <small>
                  指标 {Object.entries(fixture.expected_metrics)
                    .map(([key, value]) => `${key}=${value}`)
                    .join(" · ")}
                </small>
              </button>
            ))}
          </div>
        ) : (
          <div className="form-grid">
            <label className="span-2">
              任务名称
              <input value={title} onChange={(event) => setTitle(event.target.value)} />
            </label>
            <label className="span-2">
              仓库 URL
              <input
                value={repoUrl}
                onChange={(event) => setRepoUrl(event.target.value)}
                placeholder="https://github.com/org/repository"
              />
            </label>
            <label>
              论文 URL
              <input value={paperUrl} onChange={(event) => setPaperUrl(event.target.value)} />
            </label>
            <label>
              Commit / Tag
              <input value={commitSha} onChange={(event) => setCommitSha(event.target.value)} />
            </label>
            <label>
              指标名称
              <input value={metricName} onChange={(event) => setMetricName(event.target.value)} />
            </label>
            <label>
              论文指标
              <input
                type="number"
                step="any"
                value={expectedMetric}
                onChange={(event) => setExpectedMetric(event.target.value)}
              />
            </label>
            <label>
              允许误差
              <input
                type="number"
                step="any"
                value={tolerance}
                onChange={(event) => setTolerance(event.target.value)}
              />
            </label>
            <label className="span-2">
              启动命令
              <input
                value={command}
                onChange={(event) => setCommand(event.target.value)}
                placeholder="{python} main.py"
              />
            </label>
            <label className="span-2">
              冒烟命令（可选）
              <input
                value={smokeCommand}
                onChange={(event) => setSmokeCommand(event.target.value)}
                placeholder="留空自动执行 Python 语法编译检查"
              />
            </label>
            <label className="span-2">
              环境准备命令（每行一条，可留空）
              <input
                value={setupCommands}
                onChange={(event) => setSetupCommands(event.target.value)}
                placeholder="{python} -m pip install -r requirements.txt"
              />
            </label>
          </div>
        )}

        <label className="field-block">
          任务名称
          <input value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>

        {error && <div className="notice error">{error}</div>}
        <div className="form-actions">
          <p>创建后进入 DRAFT 状态，你可以在详情页检查命令和指标。</p>
          <button className="button primary" onClick={() => void submit()} disabled={submitting}>
            {submitting ? <Loader2 className="spin" size={16} /> : <ArrowRight size={16} />}
            创建任务
          </button>
        </div>
      </section>
    </div>
  );
}
