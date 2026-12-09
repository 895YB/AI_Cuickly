const rtf = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });

/** "12 minutes ago", "26 hours ago". */
export function timeAgo(iso: string, now: Date = new Date()): string {
  const seconds = Math.round((new Date(iso).getTime() - now.getTime()) / 1000);
  const abs = Math.abs(seconds);
  if (abs < 60) return rtf.format(seconds, "second");
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), "minute");
  if (abs < 172_800) return rtf.format(Math.round(seconds / 3600), "hour");
  return rtf.format(Math.round(seconds / 86_400), "day");
}

const month = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
export function formatMonth(yyyyMm: string): string {
  return month.format(new Date(`${yyyyMm}-01T00:00:00Z`));
}
