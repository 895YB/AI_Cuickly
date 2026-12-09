import { useQuery } from "@tanstack/react-query";
import { ApiError, apiGet, type Meta, type Readiness } from "../lib/api.ts";

async function fetchReadiness(): Promise<Readiness> {
  try {
    return await apiGet<Readiness>("/readyz");
  } catch (error) {
    // A 503 still carries per-check detail worth showing.
    if (error instanceof ApiError && error.status === 503 && error.body) {
      return error.body as Readiness;
    }
    throw error;
  }
}

export function SystemStatus() {
  const readiness = useQuery({
    queryKey: ["readyz"],
    queryFn: fetchReadiness,
    refetchInterval: 15_000,
  });
  const meta = useQuery({ queryKey: ["meta"], queryFn: () => apiGet<Meta>("/api/v1/meta") });

  return (
    <main className="mx-auto max-w-3xl px-6 py-16">
      <h1 className="font-display text-4xl">System status</h1>
      <p className="mt-2 text-slate-400">
        Is the API up, migrated and connected to its dependencies?
      </p>

      <section aria-labelledby="overall" className="mt-10 border-t border-graphite-700 pt-6">
        <h2 id="overall" className="text-sm text-slate-400">
          API readiness
        </h2>
        {readiness.isPending && <p className="mt-2">Checking…</p>}
        {readiness.isError && (
          <p role="alert" className="mt-2 text-status-critical">
            ✕ API unreachable. Is the backend running on port 8000?
          </p>
        )}
        {readiness.data && (
          <>
            <p className="mt-2 text-2xl">
              {readiness.data.status === "ready" ? (
                <span className="text-status-good">● Ready</span>
              ) : (
                <span className="text-status-warning">◐ Not ready</span>
              )}
            </p>
            <table className="mt-6 w-full text-left text-sm">
              <thead className="text-slate-400">
                <tr>
                  <th className="py-2 font-normal">Check</th>
                  <th className="py-2 font-normal">Status</th>
                  <th className="py-2 text-right font-normal">Latency</th>
                  <th className="py-2 pl-6 font-normal">Detail</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular-nums">
                {Object.entries(readiness.data.checks).map(([name, check]) => (
                  <tr key={name} className="border-t border-graphite-700">
                    <td className="py-2">{name}</td>
                    <td className="py-2">{check.status === "ok" ? "✓ ok" : "✕ fail"}</td>
                    <td className="py-2 text-right">{check.latency_ms.toFixed(1)} ms</td>
                    <td className="py-2 pl-6 text-slate-400">{check.detail ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>

      {meta.data && (
        <p className="mt-10 font-mono text-xs text-slate-400">
          {meta.data.name} v{meta.data.version} · {meta.data.environment} · currency{" "}
          {meta.data.currency}
        </p>
      )}
    </main>
  );
}
