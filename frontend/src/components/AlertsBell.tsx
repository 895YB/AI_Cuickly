import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useNavigate } from "react-router";
import { api, type Alerts } from "../lib/api.ts";
import { can } from "../lib/permissions.ts";
import { useSession } from "../lib/sessionContext.ts";
import { timeAgo } from "../lib/time.ts";
import { StatusChip } from "./chips.tsx";
import { Popover } from "./Popover.tsx";

/** Open budget and anomaly alerts. Polls every few minutes; alerts arrive after a sync. */
export function AlertsBell() {
  const session = useSession();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const canAck = can(session.currentOrg?.role, "spend:write");
  const orgId = session.currentOrg?.org_id;
  const query = useQuery({
    queryKey: ["alerts", orgId],
    queryFn: ({ signal }) => api<Alerts>("/api/v1/alerts", { signal }),
    refetchInterval: 5 * 60_000,
    enabled: !!orgId,
  });
  const ack = useMutation({
    mutationFn: (id: string) => api(`/api/v1/alerts/${id}/acknowledge`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["alerts"] }),
  });
  const open = query.data?.open ?? 0;
  const items = query.data?.items ?? [];

  return (
    <Popover
      label={open ? `Alerts, ${open} open` : "Alerts, none open"}
      align="end"
      trigger={
        <span className="relative flex size-7 items-center justify-center text-muted hover:text-fg">
          <Bell aria-hidden="true" className="size-4" />
          {open > 0 && (
            <span className="num absolute -top-0.5 -right-1 min-w-4 rounded-full bg-fg px-1 text-center text-[0.625rem] leading-4 font-semibold text-page">
              {open > 99 ? "99+" : open}
            </span>
          )}
        </span>
      }
    >
      {(close) => (
        <div className="flex w-80 flex-col text-[0.8125rem]">
          <p className="border-b border-line px-3 py-2 font-medium">Alerts</p>
          {items.length === 0 ? (
            <p className="px-3 py-4 text-muted">
              No open alerts. Budget and anomaly alerts appear here after a sync.
            </p>
          ) : (
            <ul className="max-h-96 divide-y divide-line overflow-y-auto">
              {items.slice(0, 20).map((a) => (
                <li key={a.id} className="flex flex-col gap-1 px-3 py-2.5">
                  <StatusChip
                    status={a.severity === "info" ? "warning" : a.severity}
                    label={a.title}
                  />
                  <p className="text-xs text-muted">{a.detail}</p>
                  <div className="flex items-center gap-3 text-xs">
                    <span className="text-muted">{timeAgo(a.created_at)}</span>
                    {a.link && (
                      <button
                        type="button"
                        className="text-accent-text hover:underline"
                        onClick={() => {
                          close();
                          if (a.link) void navigate(a.link);
                        }}
                      >
                        View
                      </button>
                    )}
                    {canAck && (
                      <button
                        type="button"
                        className="text-accent-text hover:underline disabled:opacity-50"
                        disabled={ack.isPending}
                        onClick={() => ack.mutate(a.id)}
                      >
                        Acknowledge
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Popover>
  );
}
