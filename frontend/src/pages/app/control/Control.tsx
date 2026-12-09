import { useSearchParams } from "react-router";
import { EvidenceChip } from "../../../components/chips.tsx";
import { TabPanel, Tabs } from "../../../components/Tabs.tsx";
import { PageHeader } from "../../../components/ui.tsx";
import { NAV } from "../../../lib/nav.ts";
import { can } from "../../../lib/permissions.ts";
import { useSession } from "../../../lib/sessionContext.ts";
import { AuditLog } from "../AuditLog.tsx";
import { Budgets } from "../cost/Budgets.tsx";
import { Access } from "./Access.tsx";
import { AlertRules } from "./AlertRules.tsx";
import { Apps } from "./Apps.tsx";

const QUESTION = NAV.find((n) => n.to === "/app/control")?.question ?? "";
const TABS = ["budgets", "apps", "rules", "access", "audit"] as const;
type Tab = (typeof TABS)[number];

export function Control() {
  const session = useSession();
  const role = session.currentOrg?.role;
  const demo = !!session.currentOrg?.is_demo;
  const [params, setParams] = useSearchParams();
  const shown: Tab[] = TABS.filter(
    (t) =>
      (t !== "access" || can(role, "members:read")) && (t !== "audit" || can(role, "audit:read")),
  );
  const raw = params.get("tab");
  const tab: Tab = shown.includes(raw as Tab) ? (raw as Tab) : "budgets";
  const setTab = (next: Tab) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        if (next === "budgets") q.delete("tab");
        else q.set("tab", next);
        return q;
      },
      { replace: true },
    );
  const labels: Record<Tab, string> = {
    budgets: "Budgets",
    apps: "Apps",
    rules: "Alert rules",
    access: "Access",
    audit: "Audit log",
  };

  return (
    <div className="flex max-w-[1200px] flex-col gap-6">
      <PageHeader
        title="Control"
        question={QUESTION}
        chips={demo ? <EvidenceChip evidence="demo" /> : undefined}
      />
      <p className="max-w-3xl text-sm text-muted">
        Cairn records decisions and raises alerts. It never blocks an app, revokes a key or changes
        anything at a provider.
      </p>
      <div className="min-w-0">
        <Tabs
          label="Control views"
          idPrefix="control"
          value={tab}
          onChange={setTab}
          tabs={shown.map((id) => ({ id, label: labels[id] }))}
        />
        <TabPanel idPrefix="control" value={tab}>
          {tab === "budgets" ? (
            <Budgets evidence={demo ? "demo" : "measured"} />
          ) : tab === "apps" ? (
            <Apps />
          ) : tab === "rules" ? (
            <AlertRules />
          ) : tab === "access" ? (
            <Access />
          ) : (
            <AuditLog embedded />
          )}
        </TabPanel>
      </div>
    </div>
  );
}
