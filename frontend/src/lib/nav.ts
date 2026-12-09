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

/** The ten rail items (no nested menus). `phase` marks workspaces not built yet. */
export type NavItem = {
  to: string;
  label: string;
  icon: LucideIcon;
  question: string;
  phase?: number;
  section?: "workspaces";
  /** Organization-wide views a team lead cannot open (they see only their teams' spend). */
  wholeOrg?: boolean;
};

/** The rail for a role: team leads do not get the organization-wide views. */
export function navFor(role: string | undefined): NavItem[] {
  return role === "team_lead" ? NAV.filter((n) => !n.wholeOrg) : NAV;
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
    phase: 10,
    section: "workspaces",
  },
  {
    to: "/app/integrations",
    label: "Integrations",
    icon: Cable,
    question: "Which providers are connected, and is their data fresh?",
  },
  {
    to: "/app/settings",
    label: "Settings",
    icon: Settings,
    question: "Organization, members, directory and audit log.",
  },
];
