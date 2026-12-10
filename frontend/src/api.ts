import type {
  AuthState,
  Fixture,
  OverviewData,
  LlmProfile,
  LlmProfileInput,
  LlmProfilesPayload,
  LlmTestResult,
  PaperAnalysis,
  PaperAnalysisRequest,
  TaskDetail,
  TaskSummary,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function accessToken(): string | null {
  const current = new URLSearchParams(window.location.search).get("token");
  if (current) {
    sessionStorage.setItem("reproduty_token", current);
    const cleanUrl = new URL(window.location.href);
    cleanUrl.searchParams.delete("token");
    window.history.replaceState({}, "", cleanUrl);
    return current;
  }
  return sessionStorage.getItem("reproduty_token");
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = accessToken();
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { "X-ReproDuty-Token": token } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new ApiError(response.status, payload?.detail ?? `请求失败：${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  me: () => request<AuthState>("/api/auth/me"),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  health: () =>
    request<{
      ok: boolean;
      llm_mode: string;
      worker_enabled: boolean;
      auth_mode: "disabled" | "token" | "feishu";
    }>("/api/health"),
  fixtures: () => request<Fixture[]>("/api/fixtures"),
  paper: (taskId: string) => request<PaperAnalysis>(`/api/tasks/${taskId}/paper`),
  analyzePaper: (taskId: string, payload: PaperAnalysisRequest) =>
    request<PaperAnalysis>(`/api/tasks/${taskId}/paper`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  llmProfiles: () => request<LlmProfilesPayload>("/api/admin/llm/profiles"),
  createLlmProfile: (payload: LlmProfileInput) =>
    request<LlmProfile>("/api/admin/llm/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLlmProfile: (id: string, payload: LlmProfileInput) =>
    request<LlmProfile>(`/api/admin/llm/profiles/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  activateLlmProfile: (id: string) =>
    request<LlmProfile>(`/api/admin/llm/profiles/${id}/activate`, { method: "POST" }),
  testLlmProfile: (id: string) =>
    request<LlmTestResult>(`/api/admin/llm/profiles/${id}/test`, { method: "POST" }),
  overview: () => request<OverviewData>("/api/metrics/overview"),
  tasks: () => request<TaskSummary[]>("/api/tasks"),
  task: (id: string) => request<TaskDetail>(`/api/tasks/${id}`),
  createTask: (payload: Record<string, unknown>) =>
    request<TaskDetail>("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  confirm: (id: string) =>
    request<TaskDetail>(`/api/tasks/${id}/confirm`, { method: "POST" }),
  retry: (id: string, note = "重新执行") =>
    request<TaskDetail>(`/api/tasks/${id}/retry`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  cancel: (id: string, note = "用户取消") =>
    request<TaskDetail>(`/api/tasks/${id}/cancel`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  escalate: (id: string, note = "需要人工确认") =>
    request<TaskDetail>(`/api/tasks/${id}/escalate`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  retryAcceptanceDoc: (id: string) =>
    request<TaskDetail>(`/api/tasks/${id}/acceptance-doc`, { method: "POST" }),
  report: async (id: string) => {
    const token = accessToken();
    const response = await fetch(`/api/tasks/${id}/report`, {
      headers: token ? { "X-ReproDuty-Token": token } : {},
    });
    if (!response.ok) throw new Error("报告尚未生成");
    return response.text();
  },
};
