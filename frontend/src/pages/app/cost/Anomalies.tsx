import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, EvidenceChip, StatusChip } from "../../../components/chips.tsx";
import { Empty, ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, Section, Table, TextInput, cell } from "../../../components/ui.tsx";
import {
  api,
  type Anomalies as AnomaliesData,
  type AnomalyStatus,
  type SpendAnomaly,
  type SpendSettings,
} from "../../../lib/api.ts";
import { formatRange } from "../../../lib/dateRange.ts";
import { formatAmount } from "../../../lib/money.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";
import { useDateRange } from "../../../lib/useDateRange.ts";

const DIMENSION = { provider: "Provider", model: "Model", project: "Project" } as const;

function day(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

export function Anomalies({ evidence }: { evidence: "measured" | "demo" }) {
  const { range } = useDateRange();
  const session = useSession();
  const canWrite = can(session.currentOrg?.role, "spend:write");
  const qc = useQueryClient();
  const [show, setShow] = useState<"open" | "all">("open");
  const query = useQuery({
    queryKey: ["spend", "anomalies", range.start, range.end],
    queryFn: ({ signal }) =>
      api<AnomaliesData>(`/api/v1/spend/anomalies?start=${range.start}&end=${range.end}`, {
        signal,
      }),
    placeholderData: keepPreviousData,
  });
  const review = useMutation({
    mutationFn: (body: {
      dimension: SpendAnomaly["dimension"];
      key: string;
      day: string;
      status: AnomalyStatus;
    }) => api("/api/v1/spend/anomalies/review", { method: "PUT", body }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["spend"] }),
  });

  if (query.isPending) return <Skeleton className="h-48 w-full" />;
  if (query.isError && !query.data)
    return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  const data = query.data;
  if (!data) return null;
  const items = show === "open" ? data.items.filter((a) => a.status === "open") : data.items;
  const t = data.thresholds;

  return (
    <div className="flex flex-col gap-8">
      <Section
        title={
          <span className="flex items-center gap-2">
            Unusual days, {formatRange(data.start, data.end)}
            {evidence === "demo" && <EvidenceChip evidence="demo" />}
          </span>
        }
        aside={
          <div className="flex gap-1" role="group" aria-label="Which anomalies to show">
            {(["open", "all"] as const).map((v) => (
              <Button
                key={v}
                size="sm"
                variant={show === v ? "secondary" : "ghost"}
                aria-pressed={show === v}
                onClick={() => setShow(v)}
              >
                {v === "open" ? "Open" : "All"}
              </Button>
            ))}
          </div>
        }
      >
        <ErrorNote error={review.error} />
        {items.length === 0 ? (
          <Empty title={show === "open" ? "No open anomalies" : "No anomalies in this range"}>
            Nothing moved more than the thresholds below. Cairn checks every provider, model and
            project against its own previous 28 days.
          </Empty>
        ) : (
          <Table head={["Day", "What", "Spend", "Usual", "Difference", "Score", "Status", ""]}>
            {items.map((a) => (
              <tr key={`${a.dimension}:${a.key}:${a.day}`}>
                <td className={`${cell} num whitespace-nowrap`}>{day(a.day)}</td>
                <td className={`${cell} max-w-56 break-words`}>
                  {a.label}
                  <div className="text-xs text-muted">{DIMENSION[a.dimension]}</div>
                </td>
                <td className={`${cell} num text-right`}>{formatAmount(a.actual)}</td>
                <td className={`${cell} num text-right text-muted`}>{formatAmount(a.baseline)}</td>
                <td className={`${cell} num text-right`}>
                  {formatAmount(a.delta, { signed: true })}
                </td>
                <td className={`${cell} num text-right text-muted`}>
                  {a.z === null ? "new" : a.z.toFixed(1)}
                </td>
                <td className={cell}>
                  {a.status === "open" ? (
                    <StatusChip
                      status={a.direction === "spike" ? "warning" : "good"}
                      label={a.direction === "spike" ? "Spike" : "Drop"}
                    />
                  ) : (
                    <Chip title={a.reason ?? undefined}>{a.status}</Chip>
                  )}
                </td>
                <td className={`${cell} text-right whitespace-nowrap`}>
                  {canWrite &&
                    (a.status === "open" ? (
                      <>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={review.isPending}
                          onClick={() => review.mutate({ ...a, status: "acknowledged" })}
                        >
                          Acknowledge
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={review.isPending}
                          onClick={() => review.mutate({ ...a, status: "dismissed" })}
                        >
                          Dismiss
                        </Button>
                      </>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={review.isPending}
                        onClick={() => review.mutate({ ...a, status: "open" })}
                      >
                        Reopen
                      </Button>
                    ))}
                </td>
              </tr>
            ))}
          </Table>
        )}
        <p className="text-xs text-muted">
          {data.method} Current thresholds: score of {t.z} or more, and at least{" "}
          {formatAmount(t.min_usd)} and {t.min_pct}% away from the usual amount. A score of "new"
          means the usual amount never varied, so any change is unusual.
        </p>
      </Section>
      {canWrite && <ThresholdSettings current={t} />}
    </div>
  );
}

function ThresholdSettings({ current }: { current: AnomaliesData["thresholds"] }) {
  const qc = useQueryClient();
  const [f, setF] = useState({
    anomaly_z: current.z,
    anomaly_min_usd: current.min_usd,
    anomaly_min_pct: current.min_pct,
  });
  const save = useMutation({
    mutationFn: () =>
      api<SpendSettings>("/api/v1/spend/settings", {
        method: "PUT",
        body: { ...f, anomaly_min_usd: f.anomaly_min_usd.replace(/[$,]/g, "") },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["spend"] }),
  });
  return (
    <Section title="Anomaly thresholds">
      <form
        className="grid grid-cols-1 gap-4 sm:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <TextInput
          label="Score at least"
          hint="2 to 10; higher flags fewer days"
          inputMode="decimal"
          value={f.anomaly_z}
          onChange={(e) => setF({ ...f, anomaly_z: e.target.value })}
        />
        <TextInput
          label="Difference at least (USD)"
          inputMode="decimal"
          value={f.anomaly_min_usd}
          onChange={(e) => setF({ ...f, anomaly_min_usd: e.target.value })}
        />
        <TextInput
          label="Difference at least (%)"
          inputMode="decimal"
          value={f.anomaly_min_pct}
          onChange={(e) => setF({ ...f, anomaly_min_pct: e.target.value })}
        />
        <div className="flex items-end">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save thresholds"}
          </Button>
        </div>
      </form>
      <ErrorNote error={save.error} />
    </Section>
  );
}
