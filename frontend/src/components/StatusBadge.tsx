import type { TaskStatus } from "../types";
import { statusLabels } from "../format";

export default function StatusBadge({ status }: { status: TaskStatus }) {
  return <span className={`status-badge status-${status.toLowerCase()}`}>{statusLabels[status]}</span>;
}
