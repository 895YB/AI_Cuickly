import { Banner } from "./states.tsx";
import { useSession } from "../lib/sessionContext.ts";

/** Team leads see spend only for their own teams; say so wherever spend is shown. */
export function TeamScopeNote() {
  const session = useSession();
  if (session.currentOrg?.role !== "team_lead") return null;
  return (
    <Banner kind="info">
      As a team lead you see spend only for the teams assigned to you. Spend that is not attributed
      to one of your teams is not included.
    </Banner>
  );
}
