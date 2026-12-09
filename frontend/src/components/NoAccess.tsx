import { ROLE_LABELS, type Role } from "../lib/api.ts";
import { useSession } from "../lib/sessionContext.ts";
import { Empty, PageHeader } from "./ui.tsx";

/** A page the current role may not read. Shown instead of requesting data the server would
 *  refuse anyway (the server stays the authority). */
export function NoAccess({ what }: { what: string }) {
  const org = useSession().currentOrg;
  const role = org?.role ? ROLE_LABELS[org.role as Role] : "";
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <PageHeader title={what} question="Not included in your role." />
      <Empty title={`${what} are not visible to your role`}>
        Your role{role ? ` (${role})` : ""} does not include this. Ask an owner or admin of{" "}
        {org?.org_name ?? "this organization"} if you need it.
      </Empty>
    </div>
  );
}
