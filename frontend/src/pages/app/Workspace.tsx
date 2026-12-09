import { Empty } from "../../components/states.tsx";
import { PageHeader } from "../../components/ui.tsx";
import { NAV } from "../../lib/nav.ts";

const PLANS: Record<string, string[]> = {
  "/app/graph": [
    "Every provider, model, app, team and person as one explorable graph",
    "Edge width shows spend in the selected range",
    "An accessible list view of the same data",
  ],
  "/app/visibility": [
    "An inventory of AI tools, models and API keys in use",
    "Which team and project each key belongs to",
    "New or unapproved tools, as soon as they appear",
  ],
  "/app/adoption": [
    "Active users and seat utilization by department",
    "Idle seats, with the evidence behind each one",
    "Which models teams actually use",
  ],
  "/app/cost": [
    "A cost explorer by provider, model, department, team and project",
    "Why spend changed: volume, mix, price and new models",
    "Forecasts, budgets, anomalies and CSV export",
  ],
  "/app/roi": [
    "Unit metrics such as cost per ticket or per feature",
    "Measured figures kept separate from estimates",
    "The assumptions behind every estimate, editable",
  ],
  "/app/control": [
    "Budgets and limits per team and project",
    "An app registry with approvals",
    "Alert rules and role management",
  ],
  "/app/optimization": [
    "Unused seats, duplicate tools and idle keys",
    "Cheaper model candidates, priced from your own usage",
    "Every recommendation shows its formula, inputs and sources",
  ],
  "/app/integrations": [
    "Read-only connectors, starting with OpenAI and Anthropic",
    "Sync status, freshness and reconciliation against provider totals",
    "Keys stored encrypted, never shown again after saving",
  ],
};

/** Honest placeholder for a workspace that is not built yet. */
export function Workspace({ path }: { path: string }) {
  const item = NAV.find((n) => n.to === path);
  if (!item) return null;
  return (
    <div className="flex max-w-3xl flex-col gap-8">
      <PageHeader title={item.label} question={item.question} />
      <Empty title={`${item.label} is not built yet`}>
        <p>It is scheduled for phase {item.phase} of the build. When it ships, it will show:</p>
        <ul className="mt-3 list-disc pl-5 text-left">
          {(PLANS[path] ?? []).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </Empty>
    </div>
  );
}
