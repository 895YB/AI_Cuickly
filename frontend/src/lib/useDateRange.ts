import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";
import { resolveRange, withRange, type Preset } from "./dateRange.ts";

export function useDateRange() {
  const [params, setParams] = useSearchParams();
  const range = useMemo(() => resolveRange(params), [params]);
  const setRange = useCallback(
    (next: { preset: Preset } | { start: string; end: string }) =>
      setParams((p) => withRange(p, next)),
    [setParams],
  );
  return { range, setRange };
}
