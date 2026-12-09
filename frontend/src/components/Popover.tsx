import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

/** Disclosure popover: a trigger button and a panel. Closes on Escape (focus returns to
 *  the trigger) and on outside click. */
export function Popover({
  trigger,
  children,
  label,
  align = "start",
  triggerClassName = "",
}: {
  trigger: ReactNode;
  children: (close: () => void) => ReactNode;
  label: string;
  align?: "start" | "end";
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const [returnFocus, setReturnFocus] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => {
    setOpen(false);
    setReturnFocus(true);
  }, []);

  useEffect(() => {
    if (!open && returnFocus) {
      button.current?.focus();
      setReturnFocus(false); // eslint-disable-line react-hooks/set-state-in-effect -- one-shot reset after focusing
    }
  }, [open, returnFocus]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-label={label}
        onClick={() => setOpen((o) => !o)}
        className={`inline-flex h-8 items-center gap-2 rounded-[2px] px-2.5 text-[0.8125rem] text-fg transition-colors duration-[120ms] hover:bg-hover ${triggerClassName}`}
      >
        {trigger}
      </button>
      {open && (
        <div
          id={id}
          className={`absolute top-full z-40 mt-1 min-w-56 rounded-[6px] border border-line bg-raised p-1 shadow-[0_8px_24px_rgb(0_0_0/0.35)] ${
            align === "end" ? "right-0" : "left-0"
          }`}
        >
          {children(close)}
        </div>
      )}
    </div>
  );
}
