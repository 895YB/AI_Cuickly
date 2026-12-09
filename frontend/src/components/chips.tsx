/** Evidence and status chips. Status always pairs color with an icon and a word. */
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Clock,
  PauseCircle,
  RefreshCw,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";

export function Chip({
  children,
  title,
  className = "",
}: {
  children: ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex h-5 items-center gap-1 rounded-[2px] border border-line px-1.5 font-mono text-[0.6875rem] font-medium tracking-[0.04em] text-muted uppercase ${className}`}
    >
      {children}
    </span>
  );
}

export type Evidence = "measured" | "estimated" | "demo";

/** Evidence grammar: measured figures carry no chip; estimates say EST, demo data says DEMO. */
export function EvidenceChip({ evidence, method }: { evidence: Evidence; method?: string }) {
  if (evidence === "measured") return null;
  if (evidence === "estimated")
    return (
      <Chip title={method ? `Estimated. ${method}` : "Estimated"}>
        EST<span className="sr-only"> (estimated{method ? `: ${method}` : ""})</span>
      </Chip>
    );
  return (
    <Chip title="Invented demo data" className="border-warning/60 text-fg">
      DEMO<span className="sr-only"> (invented demo data)</span>
    </Chip>
  );
}

export type Status =
  | "good"
  | "warning"
  | "serious"
  | "critical"
  | "healthy"
  | "stale"
  | "failing"
  | "syncing"
  | "paused";

const STATUS = {
  good: { icon: CheckCircle2, color: "text-good", label: "Good" },
  healthy: { icon: CheckCircle2, color: "text-good", label: "Healthy" },
  warning: { icon: AlertTriangle, color: "text-warning", label: "Warning" },
  stale: { icon: Clock, color: "text-warning", label: "Stale" },
  serious: { icon: AlertOctagon, color: "text-serious", label: "Serious" },
  critical: { icon: XCircle, color: "text-critical", label: "Critical" },
  failing: { icon: XCircle, color: "text-critical", label: "Failing" },
  syncing: { icon: RefreshCw, color: "text-muted", label: "Syncing" },
  paused: { icon: PauseCircle, color: "text-muted", label: "Paused" },
} as const;

export function StatusChip({ status, label }: { status: Status; label?: string }) {
  const s = STATUS[status];
  const Icon = s.icon;
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-fg">
      <Icon aria-hidden="true" className={`size-4 ${s.color}`} />
      {label ?? s.label}
    </span>
  );
}
