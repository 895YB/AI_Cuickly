/** Minimal building blocks for Phase 3 screens. The full design system replaces these in Phase 4. */
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from "react";
import { ApiError } from "../lib/api.ts";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger";
};

export function Button({ variant = "secondary", className = "", ...props }: ButtonProps) {
  const styles = {
    primary: "bg-lime-400 text-graphite-950 hover:brightness-95",
    secondary: "border border-graphite-700 text-ink-100 hover:bg-navy-800",
    danger: "border border-status-critical/60 text-status-critical hover:bg-status-critical/10",
  }[variant];
  return (
    <button
      type="button"
      className={`inline-flex h-9 items-center gap-2 rounded-[2px] px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
      {...props}
    />
  );
}

const fieldClass =
  "h-9 w-full rounded-[2px] border border-graphite-700 bg-navy-900 px-3 text-sm text-ink-100 placeholder:text-slate-400 focus:border-lime-400";

export function TextInput({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-slate-400">{label}</span>
      <input className={fieldClass} {...props} />
      {hint && <span className="text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

export function Select({
  label,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-slate-400">{label}</span>
      <select className={fieldClass} {...props}>
        {children}
      </select>
    </label>
  );
}

export function PageHeader({
  title,
  question,
  actions,
}: {
  title: string;
  question: string;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 border-b border-graphite-700 pb-5">
      <div>
        <h1 className="font-display text-3xl">{title}</h1>
        <p className="mt-1 text-sm text-slate-400">{question}</p>
      </div>
      {actions}
    </header>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message =
    error instanceof ApiError
      ? error.message
      : error instanceof TypeError // fetch() rejects with TypeError when the network fails
        ? "Could not reach the server. Check your connection and try again."
        : error instanceof Error
          ? error.message
          : "Something went wrong.";
  return (
    <p
      role="alert"
      className="border-l-2 border-status-critical bg-status-critical/10 px-3 py-2 text-sm text-ink-100"
    >
      {message}
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="border border-dashed border-graphite-700 px-6 py-10 text-center">
      <p className="text-sm text-ink-100">{title}</p>
      {children && <div className="mt-2 text-sm text-slate-400">{children}</div>}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p className="text-sm text-slate-400" role="status">
      {label}
    </p>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs tracking-[0.08em] text-slate-400 uppercase">
          <tr>
            {head.map((h) => (
              <th key={h} className="border-b border-graphite-700 py-2 pr-4 font-normal">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const cell = "border-b border-graphite-700/60 py-2.5 pr-4 align-middle";
