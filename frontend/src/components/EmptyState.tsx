import { ClipboardList } from "lucide-react";

export default function EmptyState({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="empty-state">
      <div className="empty-icon"><ClipboardList size={28} /></div>
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  );
}
