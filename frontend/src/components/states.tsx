/** Designed states for every view: loading, empty, error, stale, demo. */
import { AlertTriangle, Clock, FlaskConical, Info, RotateCw } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "../lib/api.ts";
import { errorMessage } from "../lib/errors.ts";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p className="text-sm text-muted" role="status">
      {label}
    </p>
  );
}

/** A placeholder block that matches the final layout's size. Decorative: hidden from AT. */
export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div aria-hidden="true" className={`skeleton ${className}`} />;
}

/** Inline error: plain-language message, trace ID for support, optional retry. */
export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const traceId = error instanceof ApiError ? error.traceId : null;
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 border-l-2 border-critical bg-critical/10 px-3 py-2 text-sm"
    >
      <AlertTriangle aria-hidden="true" className="size-4 shrink-0 text-critical" />
      <span className="min-w-0 flex-1">
        {errorMessage(error)}
        {traceId && <span className="ml-2 font-mono text-xs text-muted">Trace {traceId}</span>}
      </span>
      {onRetry && (
        // A plain button, not ui.tsx's Button: ui.tsx re-exports this module, and importing
        // back from it would create an import cycle that splits across chunks.
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex h-8 items-center gap-2 rounded-[2px] px-2.5 text-[0.8125rem] whitespace-nowrap text-muted transition-colors duration-[120ms] hover:bg-hover hover:text-fg"
        >
          <RotateCw aria-hidden="true" className="size-3.5" /> Retry
        </button>
      )}
    </div>
  );
}

/** What is missing, and the single action that fixes it. */
export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div
      data-empty=""
      className="flex flex-col items-center gap-2 border border-dashed border-line px-6 py-10 text-center"
    >
      <p className="text-sm font-medium text-fg">{title}</p>
      {children && <div className="max-w-md text-sm text-muted">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

type BannerKind = "demo" | "stale" | "info";
const BANNER_ICON = { demo: FlaskConical, stale: Clock, info: Info } as const;

export function Banner({
  kind,
  children,
  action,
}: {
  kind: BannerKind;
  children: ReactNode;
  action?: ReactNode;
}) {
  const Icon = BANNER_ICON[kind];
  const tone =
    kind === "demo"
      ? "demo-stripes border-warning/50"
      : kind === "stale"
        ? "border-warning/50 bg-warning/10"
        : "border-line bg-raised";
  return (
    <div
      role={kind === "info" ? undefined : "status"}
      className={`flex flex-wrap items-center gap-3 border px-4 py-2 text-sm ${tone}`}
    >
      <Icon
        aria-hidden="true"
        className={`size-4 shrink-0 ${kind === "info" ? "text-muted" : "text-warning"}`}
      />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
}
