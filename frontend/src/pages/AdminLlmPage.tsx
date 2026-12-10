import { useEffect, useState } from "react";
import { Check, KeyRound, Loader2, PlugZap, RotateCcw, Save } from "lucide-react";
import { api } from "../api";
import type { LlmProfile, LlmProfilesPayload } from "../types";

const emptyForm = {
  name: "",
  provider: "openai-compatible",
  model: "",
  base_url: "",
  api_key: "",
  temperature: "0.1",
  timeout_seconds: "30",
};

export default function AdminLlmPage() {
  const [data, setData] = useState<LlmProfilesPayload | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [testResult, setTestResult] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      setData(await api.llmProfiles());
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "模型配置加载失败");
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const set = (key: keyof typeof emptyForm, value: string) =>
    setForm((current) => ({ ...current, [key]: value }));

  const startEdit = (profile: LlmProfile) => {
    setEditingId(profile.id);
    setForm({
      name: profile.name,
      provider: profile.provider,
      model: profile.model,
      base_url: profile.base_url,
      api_key: "",
      temperature: String(profile.temperature),
      timeout_seconds: String(profile.timeout_seconds),
    });
  };

  const resetForm = () => {
    setEditingId(null);
    setForm(emptyForm);
  };

  const submit = async () => {
    setBusy("save");
    setError("");
    try {
      const payload = {
        name: form.name,
        provider: form.provider,
        model: form.model,
        base_url: form.base_url,
        temperature: Number(form.temperature),
        timeout_seconds: Number(form.timeout_seconds),
        ...(form.api_key ? { api_key: form.api_key } : {}),
      };
      if (editingId) {
        await api.updateLlmProfile(editingId, payload);
      } else {
        await api.createLlmProfile({ ...payload, api_key: form.api_key });
      }
      resetForm();
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "保存失败");
    } finally {
      setBusy("");
    }
  };

  const activate = async (profile: LlmProfile) => {
    setBusy(profile.id);
    setError("");
    try {
      await api.activateLlmProfile(profile.id);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "启用失败");
    } finally {
      setBusy("");
    }
  };

  const test = async (profile: LlmProfile) => {
    setBusy(`test-${profile.id}`);
    setTestResult("");
    setError("");
    try {
      const result = await api.testLlmProfile(profile.id);
      setTestResult(
        `${profile.name} 连接成功：${result.reply}（${result.latency_seconds}s）`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "连接测试失败");
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="page-stack narrow-page">
      <section className="page-intro">
        <span className="section-kicker">MODEL OPERATIONS</span>
        <h2>模型配置</h2>
        <p>支持任何 OpenAI-compatible 服务；密钥加密保存，只在服务端解密。</p>
      </section>

      {error && <div className="notice error">{error}</div>}
      {testResult && <div className="notice success">{testResult}</div>}

      <section className="panel form-panel">
        <div className="panel-heading">
          <div>
            <span className="section-kicker">PROFILE</span>
            <h3>{editingId ? "编辑模型配置" : "新增模型配置"}</h3>
          </div>
          {editingId && (
            <button className="button secondary" onClick={resetForm}>
              取消编辑
            </button>
          )}
        </div>
        <div className="form-grid">
          <label>
            名称
            <input value={form.name} onChange={(event) => set("name", event.target.value)} placeholder="DeepSeek / Qwen" />
          </label>
          <label>
            供应商
            <input value={form.provider} onChange={(event) => set("provider", event.target.value)} placeholder="openai-compatible" />
          </label>
          <label>
            模型
            <input value={form.model} onChange={(event) => set("model", event.target.value)} placeholder="deepseek-chat" />
          </label>
          <label>
            超时（秒）
            <input type="number" value={form.timeout_seconds} onChange={(event) => set("timeout_seconds", event.target.value)} />
          </label>
          <label className="span-2">
            Base URL
            <input value={form.base_url} onChange={(event) => set("base_url", event.target.value)} placeholder="https://api.deepseek.com" />
          </label>
          <label className="span-2">
            API Key {editingId && <small>（留空保持不变）</small>}
            <input type="password" value={form.api_key} onChange={(event) => set("api_key", event.target.value)} placeholder={editingId ? "••••••••" : "sk-..."} />
          </label>
          <label>
            温度
            <input type="number" step="0.1" min="0" max="2" value={form.temperature} onChange={(event) => set("temperature", event.target.value)} />
          </label>
        </div>
        <div className="form-actions">
          <button className="button primary" disabled={busy === "save"} onClick={() => void submit()}>
            {busy === "save" ? <Loader2 className="spin" size={16} /> : <Save size={16} />}
            {editingId ? "保存修改" : "新增配置"}
          </button>
        </div>
      </section>

      <section className="panel form-panel">
        <div className="panel-heading">
          <div>
            <span className="section-kicker">CURRENT</span>
            <h3>当前模型</h3>
          </div>
          <span className="inline-result pass">
            <PlugZap size={14} />
            {data?.active.name ?? "规则回退"}
          </span>
        </div>
        <div className="llm-profile-list">
          {(data?.profiles ?? []).map((profile) => (
            <div className="llm-profile-card" key={profile.id}>
              <div className="llm-profile-main">
                <strong>
                  {profile.name}
                  {profile.is_active ? (
                    <span className="active-chip"><Check size={12} /> 活动</span>
                  ) : null}
                </strong>
                <code>{profile.model}</code>
                <span className="muted">{profile.base_url} · {profile.api_key_hint}</span>
              </div>
              <div className="llm-profile-actions">
                {!profile.is_active && profile.enabled && (
                  <button className="button secondary" disabled={busy === profile.id} onClick={() => void activate(profile)}>
                    <RotateCcw size={14} /> 启用
                  </button>
                )}
                <button className="button secondary" disabled={busy === `test-${profile.id}`} onClick={() => void test(profile)}>
                  {busy === `test-${profile.id}` ? <Loader2 className="spin" size={14} /> : <PlugZap size={14} />}
                  测试
                </button>
                <button className="button secondary" onClick={() => startEdit(profile)}>
                  <KeyRound size={14} /> 编辑
                </button>
              </div>
            </div>
          ))}
          {!data?.profiles.length && (
            <p className="muted">还没有模型配置，新增后将自动成为活动配置。</p>
          )}
        </div>
      </section>
    </div>
  );
}
