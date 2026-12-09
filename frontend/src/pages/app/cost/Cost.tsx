import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Navigate, useSearchParams } from "react-router";
import { EvidenceChip } from "../../../components/chips.tsx";
import { TabPanel, Tabs } from "../../../components/Tabs.tsx";
import { ErrorNote, Skeleton } from "../../../components/states.tsx";
import { Button, PageHeader } from "../../../components/ui.tsx";
import { api, download, type SpendSummary } from "../../../lib/api.ts";
import { NAV } from "../../../lib/nav.ts";
import { TeamScopeNote } from "../../../components/TeamScopeNote.tsx";
import { useDateRange } from "../../../lib/useDateRange.ts";
import { Anomalies } from "./Anomalies.tsx";
import { Explorer, type Source } from "./Explorer.tsx";
import { Subscriptions } from "./Subscriptions.tsx";

const QUESTION = NAV.find((n) => n.to === "/app/cost")?.question ?? "";
const TABS = ["explorer", "subscriptions", "anomalies"] as const;
type Tab = (typeof TABS)[number];

export function Cost() {
  const [params] = useSearchParams();
  if (params.get("tab") === "budgets") {
    // Budgets moved to Control (phase 9); older links and alert emails still point here.
    return <Navigate to={`/app/control?${params.toString()}`} replace />;
  }
  return <CostPage />;
}

function CostPage() {
  const { range } = useDateRange();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "explorer";
  const groupBy = params.get("group") ?? "provider";
  const source = (params.get("source") ?? "") as Source;
  const setTab = (next: Tab) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        if (next === "explorer") q.delete("tab");
        else q.set("tab", next);
        return q;
      },
      { replace: true },
    );

  const summary = useQuery({
    queryKey: ["spend", "summary", range.start, range.end],
    queryFn: ({ signal }) =>
      api<SpendSummary>(`/api/v1/spend/summary?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const exportCsv = useMutation({
    mutationFn: () => {
      const q = new URLSearchParams({ start: range.start, end: range.end, group_by: groupBy });
      if (source) q.set("source", source);
      return download(
        `/api/v1/spend/export.csv?${q.toString()}`,
        `cairn-spend-${range.start}-${range.end}.csv`,
      );
    },
  });
  const data = summary.data;
  const openAnomalies = data?.open_anomalies ?? 0;

  return (
    <div className="flex max-w-[1200px] flex-col gap-6">
      <PageHeader
        title="Cost"
        question={QUESTION}
        chips={data?.evidence === "demo" ? <EvidenceChip evidence="demo" /> : undefined}
        actions={
          <Button onClick={() => exportCsv.mutate()} disabled={exportCsv.isPending}>
            {exportCsv.isPending ? "Preparing…" : "Export CSV"}
          </Button>
        }
      />
      <ErrorNote error={exportCsv.error} />
      <TeamScopeNote />
      <div className="min-w-0">
        <Tabs
          label="Cost views"
          idPrefix="cost"
          value={tab}
          onChange={setTab}
          tabs={[
            { id: "explorer", label: "Explorer" },
            { id: "subscriptions", label: "Subscriptions" },
            {
              id: "anomalies",
              label: `Anomalies${openAnomalies ? ` (${openAnomalies} open)` : ""}`,
            },
          ]}
        />
        <TabPanel idPrefix="cost" value={tab}>
          {summary.isPending ? (
            <div aria-busy="true" aria-label="Loading cost" className="flex flex-col gap-6">
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-72 w-full" />
            </div>
          ) : summary.isError && !data ? (
            <ErrorNote error={summary.error} onRetry={() => void summary.refetch()} />
          ) : data ? (
            tab === "explorer" ? (
              <Explorer summary={data} refreshing={summary.isPlaceholderData} />
            ) : tab === "subscriptions" ? (
              <Subscriptions evidence={data.evidence} />
            ) : (
              <Anomalies evidence={data.evidence} />
            )
          ) : null}
        </TabPanel>
      </div>
    </div>
  );
}
