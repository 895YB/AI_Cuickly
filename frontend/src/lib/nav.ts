import {
  Boxes,
  Cable,
  Coins,
  Gauge,
  LayoutDashboard,
  type LucideIcon,
  Network,
  Settings,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { can, type UiPermission } from "./permissions.ts";

/** The ten rail items (no nested menus). */
export type NavItem = {
  to: string;
  label: string;
  icon: LucideIcon;
  question: string;
  section?: "workspaces";
  /** Organization-wide views a team lead cannot open (they see only their teams' spend). */
  wholeOrg?: boolean;
  /** Shown only to roles with this permission (the page's data needs it). */
  permission?: UiPermission;
};

/** The rail for a role: team leads do not get the organization-wide views. */
export function navFor(role: string | undefined): NavItem[] {
  return NAV.filter(
    (n) => !(role === "team_lead" && n.wholeOrg) && (!n.permission || can(role, n.permission)),
  );
}

export const NAV: NavItem[] = [
  {
    to: "/app/overview",
    label: "Overview",
    icon: LayoutDashboard,
    question: "Where is AI money going, and is anything off?",
  },
  {
    to: "/app/graph",
    label: "Asset Graph",
    icon: Network,
    question: "How does spend flow from providers through keys and models to projects?",
    wholeOrg: true,
  },
  {
    to: "/app/visibility",
    label: "Visibility",
    icon: Boxes,
    question: "Which AI tools, models and keys are in use?",
    section: "workspaces",
    wholeOrg: true,
  },
  {
    to: "/app/adoption",
    label: "Adoption",
    icon: TrendingUp,
    question: "Who uses AI, how much, and which seats sit idle?",
    section: "workspaces",
  },
  {
    to: "/app/cost",
    label: "Cost",
    icon: Coins,
    question: "What did AI cost, why did it change, and where is it heading?",
    section: "workspaces",
  },
  {
    to: "/app/roi",
    label: "ROI",
    icon: Gauge,
    question: "What does each AI dollar return?",
    section: "workspaces",
  },
  {
    to: "/app/control",
    label: "Control",
    icon: ShieldCheck,
    question: "Which budgets, approvals and alert rules keep AI spend in check?",
    section: "workspaces",
  },
  {
    to: "/app/optimization",
    label: "Optimization",
    icon: Sparkles,
    question: "Where can we spend less for the same result?",
    section: "workspaces",
  },
  {
    to: "/app/integrations",
    label: "Integrations",
    icon: Cable,
    question: "Which providers are connected, and is their data fresh?",
    permission: "integrations:read",
  },
  {
    to: "/app/settings",
    label: "Settings",
    icon: Settings,
    question: "Organization, members, directory and audit log.",
  },
];
