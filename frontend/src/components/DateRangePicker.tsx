import { CalendarDays, Check, ChevronDown } from "lucide-react";
import { useState, type FormEvent } from "react";
import { PRESETS, todayUtc } from "../lib/dateRange.ts";
import { useDateRange } from "../lib/useDateRange.ts";
import { Popover } from "./Popover.tsx";
import { Button } from "./ui.tsx";

/** Presets as rows, a bold check on the selection, the custom range behind a hairline. */
const SHORT: Record<string, string> = {
  "7d": "7d",
  "30d": "30d",
  "90d": "90d",
  mtd: "MTD",
  last_month: "Last mo.",
  custom: "Custom",
};

export function DateRangePicker() {
  const { range, setRange } = useDateRange();
  return (
    <Popover
      label={`Date range: ${range.label}. Change date range`}
      trigger={
        <>
          <CalendarDays aria-hidden="true" className="hidden size-4 text-muted sm:block" />
          <span className="num sr-only text-[0.8125rem] whitespace-nowrap sm:not-sr-only">
            {range.label}
          </span>
          {/* Narrow screens: a short form; the full label above stays for screen readers. */}
          <span aria-hidden="true" className="num text-[0.8125rem] whitespace-nowrap sm:hidden">
            {SHORT[range.preset]}
          </span>
          <ChevronDown aria-hidden="true" className="size-3.5 text-muted" />
        </>
      }
    >
      {(close) => (
        <div className="w-64">
          <ul className="flex flex-col py-1">
            {PRESETS.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  aria-current={range.preset === p.id ? "true" : undefined}
                  onClick={() => {
                    setRange({ preset: p.id });
                    close();
                  }}
                  className="flex h-8 w-full items-center gap-2 rounded-[2px] px-2 text-left text-[0.8125rem] hover:bg-hover"
                >
                  <span className="flex size-4 items-center justify-center">
                    {range.preset === p.id && (
                      <Check
                        aria-hidden="true"
                        strokeWidth={3}
                        className="size-4 text-accent-text"
                      />
                    )}
                  </span>
                  {p.label}
                </button>
              </li>
            ))}
          </ul>
          <CustomRange
            start={range.start}
            end={range.end}
            onApply={(start, end) => {
              setRange({ start, end });
              close();
            }}
          />
        </div>
      )}
    </Popover>
  );
}

function CustomRange({
  start,
  end,
  onApply,
}: {
  start: string;
  end: string;
  onApply: (s: string, e: string) => void;
}) {
  const [from, setFrom] = useState(start);
  const [to, setTo] = useState(end);
  const today = todayUtc();
  const invalid = !from || !to || from > to || to > today;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!invalid) onApply(from, to);
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-2 border-t border-line p-2">
      <span className="eyebrow">Custom range (UTC)</span>
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1 text-xs text-muted">
          From
          <input
            type="date"
            value={from}
            max={today}
            onChange={(e) => setFrom(e.target.value)}
            className="h-8 rounded-[2px] border border-line bg-surface px-1.5 text-xs text-fg"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted">
          To
          <input
            type="date"
            value={to}
            max={today}
            onChange={(e) => setTo(e.target.value)}
            className="h-8 rounded-[2px] border border-line bg-surface px-1.5 text-xs text-fg"
          />
        </label>
      </div>
      <Button type="submit" size="sm" variant="secondary" disabled={invalid}>
        Apply
      </Button>
    </form>
  );
}
