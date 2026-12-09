import type { TaskStatus } from "./types";

export const statusLabels: Record<TaskStatus, string> = {
  DRAFT: "待确认",
  QUEUED: "排队中",
  PREPARING: "准备中",
  RUNNING: "执行中",
  EVALUATING: "评估中",
  SUCCEEDED: "已复现",
  FAILED: "未通过",
  NEEDS_HUMAN: "待人工",
  CANCELLED: "已取消",
};

export function formatDate(value?: string) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function formatDuration(value?: number | null) {
  if (value == null) return "—";
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  if (value < 60) return `${value.toFixed(1)} s`;
  return `${Math.floor(value / 60)}m ${Math.round(value % 60)}s`;
}

export function shortRepo(url: string) {
  return url.replace(/^https?:\/\//, "").replace(/\.git$/, "");
}
