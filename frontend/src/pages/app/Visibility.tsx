import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Chip } from "../../components/chips.tsx";
import {
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Section,
  Table,
  cell,
} from "../../components/ui.tsx";
import { api, type EntityKind, type Inventory } from "../../lib/api.ts";
import { formatAmount } from "../../lib/money.ts";
import { EvidenceChip } from "../../components/chips.tsx";
import { NAV } from "../../lib/nav.ts";
import { useDateRange } from "../../lib/useDateRange.ts";
import { ProviderLogo } from "../../components/ProviderLogo.tsx";

const QUESTION = NAV.find((n) => n.to === "/app/visibility")?.question ?? "";
const KIND_LABEL: Record<EntityKind, string> = {
  project: "Project",
  workspace: "Workspace",
  api_key: "API key",
};
const n = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

function Count({ value }: { value: number }) {
  return (
    <span title={n.format(value)}>
      {value >= 10_000_000 ? compact.format(value) : n.format(value)}
    </span>
  );
}

export function Visibility() {
  const { range } = useDateRange();
  const query = useQuery({
    queryKey: ["inventory", range.start, range.end],
    queryFn: ({ signal }) =>
      api<Inventory>(`/api/v1/inventory?start=${range.start}&end=${range.end}`, { signal }),
    placeholderData: keepPreviousData,
  });
  const data = query.data;
  const keys = data?.assets.filter((a) => a.kind === "api_key") ?? [];
  const scopes = data?.assets.filter((a) => a.kind !== "api_key") ?? [];

  return (
    <div className="flex max-w-[1200px] flex-col gap-8">
      <PageHeader
        title="Visibility"
        question={QUESTION}
        chips={data?.evidence === "demo" ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <ErrorNote error={query.error} onRetry={() => void query.refetch()} />
      {query.isPending ? (
        <Loading />
      ) : data && data.evidence === "none" ? (
        <Empty
          title="Nothing to inventory yet"
          action={
            <Link
              to="/app/integrations"
              className="inline-flex h-9 items-center px-3 text-sm text-accent-text underline-offset-4 hover:underline"
            >
              Go to Integrations
            </Link>
          }
        >
          The inventory lists the models, projects, workspaces and API keys found in your connected
          providers. Connect OpenAI or Anthropic to fill it.
        </Empty>
      ) : data ? (
        <div className={`flex flex-col gap-10 ${query.isPlaceholderData ? "opacity-60" : ""}`}>
          <Section title={`Models used, ${range.label.toLowerCase()} (${data.models.length})`}>
            {data.models.length === 0 ? (
              <p className="text-sm text-muted">No model usage in this range.</p>
            ) : (
              <Table
                head={[
                  "Model",
                  "Spend",
                  "Input tokens",
                  "Output tokens",
                  "Cache tokens",
                  "Requests",
                  "Last used",
                ]}
              >
                {data.models.map((m) => (
                  <tr key={`${m.provider}:${m.model}`}>
                    <td className={cell}>
                      <div className="flex items-center gap-2.5">
                        <ProviderLogo provider={m.provider} size={18} />
                        <div>
                          <div className="font-mono text-[0.8125rem]">{m.model}</div>
                          <div className="text-xs text-muted">{m.provider}</div>
                        </div>
                      </div>
                    </td>
                    <td className={`${cell} num text-right`}>{formatAmount(m.spend)}</td>
                    <td className={`${cell} num text-right`}>
                      <Count value={m.input_tokens} />
                    </td>
                    <td className={`${cell} num text-right`}>
                      <Count value={m.output_tokens} />
                    </td>
                    <td className={`${cell} num text-right`}>
                      <Count value={m.cache_tokens} />
                    </td>
                    <td className={`${cell} num text-right`}>
                      <Count value={m.requests} />
                    </td>
                    <td className={`${cell} font-mono text-xs text-muted`}>{m.last_seen}</td>
                  </tr>
                ))}
              </Table>
            )}
          </Section>
          <AssetTable title="API keys" rows={keys} />
          <AssetTable title="Projects and workspaces" rows={scopes} />
          {data.evidence === "demo" ? (
            <p className="text-xs text-muted">
              Demo data for {data.start} to {data.end} (UTC): real model names with invented usage
              and spend, and invented workspaces and API keys, consistent with the demo Overview and
              Cost pages. Connect a provider in a real organization to see your own.
            </p>
          ) : (
            <p className="text-xs text-muted">
              Spend is measured from provider cost reports for {data.start} to {data.end} (UTC).
              Token counts come from usage reports and are not available for every charge, for
              example web search. GitHub Copilot seats and usage are on the Adoption page.
            </p>
          )}
        </div>
      ) : null}
    </div>
  );
}

function AssetTable({ title, rows }: { title: string; rows: Inventory["assets"] }) {
  if (!rows.length) return null;
  return (
    <Section title={`${title} (${rows.length})`}>
      <Table head={["Name", "Type", "Spend", "Cairn project", "Status"]}>
        {rows.map((a) => (
          <tr key={a.id}>
            <td className={cell}>
              <div className="flex flex-wrap items-center gap-2">
                {a.name}
                {a.hint && <span className="font-mono text-xs text-muted">…{a.hint}</span>}
              </div>
              <div className="flex items-center gap-1.5 text-xs text-muted">
                <ProviderLogo provider={a.provider} size={12} />
                {a.provider} · {a.integration}
              </div>
            </td>
            <td className={cell}>{KIND_LABEL[a.kind]}</td>
            <td className={`${cell} num text-right`}>{formatAmount(a.spend)}</td>
            <td className={cell}>
              {a.project ?? <span className="text-muted">Unattributed</span>}
            </td>
            <td className={cell}>
              {!a.discovered ? (
                <Chip title="Seen in usage data but not in the provider's list, for example a deleted key">
                  Not listed
                </Chip>
              ) : (
                <span className="text-muted">{a.status ?? "—"}</span>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </Section>
  );
}
