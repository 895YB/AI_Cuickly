/** The Cairn logomark: three stacked stones. Uses the theme's accent ink. */
export function Logomark({ size = 20, className = "" }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden="true" className={className}>
      <g fill="var(--c-accent-text)">
        <rect x="2" y="14" width="16" height="4" rx="2" />
        <rect x="4.5" y="8" width="11" height="4" rx="2" />
        <rect x="7" y="2" width="6" height="4" rx="2" />
      </g>
    </svg>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <Logomark />
      <span className="text-[0.9375rem] font-semibold tracking-[0.01em]">Cairn</span>
    </span>
  );
}
