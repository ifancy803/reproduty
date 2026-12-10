export type TaskStatus =
  | "DRAFT"
  | "QUEUED"
  | "PREPARING"
  | "RUNNING"
  | "EVALUATING"
  | "SUCCEEDED"
  | "FAILED"
  | "NEEDS_HUMAN"
  | "CANCELLED";

export interface TaskSummary {
  id: string;
  title: string;
  status: TaskStatus;
  repo_url: string;
  paper_url?: string;
  commit_sha?: string;
  fixture_key?: string;
  expected_metrics: Record<string, number>;
  created_by_open_id?: string;
  created_by_name?: string;
  acceptance_doc_token?: string;
  acceptance_doc_url?: string;
  acceptance_doc_status?: "PENDING" | "CREATED" | "FAILED" | "DISABLED";
  acceptance_doc_error?: string;
  acceptance_doc_created_at?: string;
  created_at: string;
  updated_at: string;
}

export interface MetricObservation {
  id: number;
  name: string;
  observed_value: number | null;
  expected_value: number;
  tolerance: number;
  passed: number;
}

export interface Evidence {
  id: number;
  kind: string;
  locator?: string;
  content: string;
  created_at: string;
}

export interface Run {
  id: string;
  attempt: number;
  state: TaskStatus;
  workspace_path?: string;
  environment_snapshot: Record<string, unknown> | string;
  started_at?: string;
  finished_at?: string;
  exit_code?: number;
  duration_seconds?: number;
  failure_category?: string;
  diagnosis: {
    category?: string;
    confidence?: number;
    summary?: string;
    evidence_snippets?: string[];
    suggestions?: string[];
    mode?: string;
  };
  confidence?: number;
  evidence: Evidence[];
  metrics: MetricObservation[];
}

export interface TaskEvent {
  id: number;
  event_type: string;
  from_status?: string;
  to_status?: string;
  message: string;
  created_at: string;
}

export interface TaskDetail extends TaskSummary {
  status_detail?: string;
  timeout_seconds: number;
  run_command: string[];
  smoke_command: string[];
  setup_commands: string[][];
  events: TaskEvent[];
  runs: Run[];
  escalations: Array<Record<string, unknown>>;
}

export interface OverviewData {
  total: number;
  counts: Record<string, number>;
  average_duration_seconds: number | null;
  failure_categories: Array<{ failure_category: string; count: number }>;
  recent_tasks: TaskSummary[];
}

export interface Fixture {
  key:
    | "success"
    | "metric-mismatch"
    | "dependency-failure"
    | "timeout"
    | "cv-deep-learning"
    | "time-series-forecasting";
  title: string;
  description: string;
  expected_metrics: Record<string, number>;
  timeout_seconds: number;
}

export interface PaperDataset {
  name: string;
  role: string;
  notes: string;
  status: string;
}

export interface PaperRequirement {
  id: string;
  kind: string;
  claim: string;
  section: string;
  status: string;
  notes: string;
}

export interface PaperMetric {
  name: string;
  value: number | null;
  tolerance: number | null;
  notes: string;
}

export interface PaperAssumption {
  text: string;
  source: string;
}

export interface PaperSpec {
  title: string;
  summary: string;
  objective: string;
  datasets: PaperDataset[];
  requirements: PaperRequirement[];
  metrics: PaperMetric[];
  assumptions: PaperAssumption[];
  risks: string[];
}

export interface PaperAnalysis {
  paper_title: string;
  paper_url: string;
  generated_by: "llm" | "fallback";
  generated_at: string;
  spec: PaperSpec;
}

export interface PaperAnalysisRequest {
  paper_url?: string;
  paper_text?: string;
}

export interface AuthUser {
  open_id: string;
  name: string;
  avatar_url: string;
  tenant_key: string;
  role?: "admin" | "member";
}

export interface AuthState {
  authenticated: boolean;
  auth_mode: "disabled" | "token" | "feishu";
  user: AuthUser | null;
}

export interface LlmProfile {
  id: string;
  name: string;
  provider: string;
  model: string;
  base_url: string;
  api_key_hint: string;
  temperature: number;
  timeout_seconds: number;
  enabled: number;
  is_active: number;
  updated_by_open_id?: string;
  created_at: string;
  updated_at: string;
}

export interface LlmActiveSummary {
  source: "profile" | "environment" | "none";
  profile_id?: string;
  name: string;
  provider?: string;
  model: string;
  base_url?: string;
  api_key_hint?: string;
}

export interface LlmProfilesPayload {
  profiles: LlmProfile[];
  active_profile_id: string | null;
  active: LlmActiveSummary;
}

export interface LlmProfileInput {
  name?: string;
  provider?: string;
  model?: string;
  base_url?: string;
  api_key?: string;
  temperature?: number;
  timeout_seconds?: number;
  enabled?: boolean;
}

export interface LlmTestResult {
  ok: boolean;
  mode: string;
  latency_seconds: number;
  reply: string;
}
