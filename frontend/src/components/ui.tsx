/** Cairn primitives. Every color comes from a semantic token, so components work on dark and paper. */
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from "react";
import { forwardRef, useId, useLayoutEffect, useRef } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-on-accent hover:brightness-95 font-medium",
  secondary: "border border-line text-fg hover:bg-hover",
  ghost: "text-muted hover:text-fg hover:bg-hover",
  danger: "border border-critical/60 text-critical hover:bg-critical/10",
};
const SIZES: Record<Size, string> = { sm: "h-8 px-2.5 text-[0.8125rem]", md: "h-9 px-3 text-sm" };

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: Size;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", className = "", type = "button", ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={`inline-flex items-center justify-center gap-2 rounded-[2px] whitespace-nowrap transition-colors duration-[120ms] disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${SIZES[size]} ${className}`}
      {...props}
    />
  );
});

/** Icon-only button. A label is required: it is the accessible name and the tooltip. */
export function IconButton({
  label,
  children,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex size-8 items-center justify-center rounded-[2px] text-muted transition-colors duration-[120ms] hover:bg-hover hover:text-fg ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export const fieldClass =
  "h-9 w-full rounded-[2px] border border-line bg-surface px-3 text-sm text-fg placeholder:text-muted hover:border-muted focus:border-accent-text aria-[invalid=true]:border-critical";

type FieldExtras = { label: string; hint?: string; error?: string | null };

export function TextInput({
  label,
  hint,
  error,
  id,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & FieldExtras) {
  const auto = useId();
  const inputId = id ?? auto;
  const describedBy = error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined;
  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={inputId} className="text-muted">
        {label}
      </label>
      <input
        id={inputId}
        className={fieldClass}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...props}
      />
      {error ? (
        <span id={`${inputId}-error`} className="text-xs text-critical">
          {error}
        </span>
      ) : (
        hint && (
          <span id={`${inputId}-hint`} className="text-xs text-muted">
            {hint}
          </span>
        )
      )}
    </div>
  );
}

export function Select({
  label,
  error,
  children,
  id,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & FieldExtras & { children: ReactNode }) {
  const auto = useId();
  const selectId = id ?? auto;
  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={selectId} className="text-muted">
        {label}
      </label>
      <select
        id={selectId}
        className={fieldClass}
        aria-invalid={error ? true : undefined}
        {...props}
      >
        {children}
      </select>
      {error && <span className="text-xs text-critical">{error}</span>}
    </div>
  );
}

/** Every page header: title, the business question it answers, and its actions. */
export function PageHeader({
  title,
  question,
  actions,
  chips,
}: {
  title: string;
  question: string;
  actions?: ReactNode;
  chips?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-5">
      <div className="min-w-0">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-[-0.01em]">{title}</h1>
          {chips}
        </div>
        <p className="mt-1 text-sm text-muted">{question}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** A hairline-divided section with an optional heading row. Preferred over cards. */
export function Section({
  title,
  aside,
  children,
  className = "",
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`flex min-w-0 flex-col gap-3 ${className}`}>
      {(title || aside) && (
        <div className="flex items-center justify-between gap-3">
          {title && <h2 className="text-sm font-medium">{title}</h2>}
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Table({
  head,
  children,
  caption,
}: {
  head: string[];
  children: ReactNode;
  caption?: string;
}) {
  const tableRef = useRef<HTMLTableElement>(null);
  // Each header takes the alignment of its column's cells, so the labels of right-aligned
  // number columns sit over their numbers. Runs after every render: rows can change.
  useLayoutEffect(() => {
    const table = tableRef.current;
    const row = table?.tBodies[0]?.rows[0];
    const headers = table?.tHead?.rows[0]?.cells;
    if (!row || !headers || row.cells.length !== headers.length) return;
    Array.from(headers).forEach((th, i) => {
      const td = row.cells.item(i);
      const align = td ? getComputedStyle(td).textAlign : "";
      th.style.textAlign = align === "right" || align === "end" ? "right" : "";
    });
  });
  return (
    // relative: keeps the sr-only header label inside the scroll box on narrow screens.
    <div className="relative overflow-x-auto">
      <table ref={tableRef} className="w-full text-left text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="text-xs tracking-[0.08em] text-muted uppercase">
          <tr>
            {head.map((h, i) => (
              <th
                key={`${h}-${i}`}
                scope="col"
                className="border-b border-line py-2 pr-4 font-normal"
              >
                {h || <span className="sr-only">Actions</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const cell = "border-b border-line/60 py-2.5 pr-4 align-middle";

export { Empty, ErrorNote, Loading } from "./states.tsx";
