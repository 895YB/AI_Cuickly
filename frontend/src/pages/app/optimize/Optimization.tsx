import { useSearchParams } from "react-router";
import { EvidenceChip } from "../../../components/chips.tsx";
import { TabPanel, Tabs } from "../../../components/Tabs.tsx";
import { TeamScopeNote } from "../../../components/TeamScopeNote.tsx";
import { PageHeader } from "../../../components/ui.tsx";
import { NAV } from "../../../lib/nav.ts";
import { useSession } from "../../../lib/sessionContext.ts";
import { ModelLab } from "./ModelLab.tsx";
import { Prices } from "./Prices.tsx";
import { Recommendations } from "./Recommendations.tsx";
import { Settings } from "./Settings.tsx";

const QUESTION = NAV.find((n) => n.to === "/app/optimization")?.question ?? "";
const TABS = ["recommendations", "models", "prices", "settings"] as const;
type Tab = (typeof TABS)[number];
const LABELS: Record<Tab, string> = {
  recommendations: "Recommendations",
  models: "Model comparison",
  prices: "Price catalog",
  settings: "Settings",
};

export function Optimization() {
  const session = useSession();
  const demo = !!session.currentOrg?.is_demo;
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "recommendations";
  const setTab = (next: Tab) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        if (next === "recommendations") q.delete("tab");
        else q.set("tab", next);
        return q;
      },
      { replace: true },
    );

  return (
    <div className="flex max-w-[1200px] flex-col gap-6">
      <PageHeader
        title="Optimization"
        question={QUESTION}
        chips={demo ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <TeamScopeNote />
      <p className="max-w-3xl text-sm text-muted">
        Recommendations come from fixed rules over your data. Each shows its formula and every input
        with its source. Accepting or dismissing one records a decision only: Cairn never changes
        seats, keys or models at a provider.
      </p>
      <div className="min-w-0">
        <Tabs
          label="Optimization views"
          idPrefix="optimize"
          value={tab}
          onChange={setTab}
          tabs={TABS.map((id) => ({ id, label: LABELS[id] }))}
        />
        <TabPanel idPrefix="optimize" value={tab}>
          {tab === "recommendations" ? (
            <Recommendations />
          ) : tab === "models" ? (
            <ModelLab />
          ) : tab === "prices" ? (
            <Prices />
          ) : (
            <Settings />
          )}
        </TabPanel>
      </div>
    </div>
  );
}
