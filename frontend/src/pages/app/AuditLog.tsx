import { useInfiniteQuery } from "@tanstack/react-query";
import {
  Button,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Table,
  cell,
} from "../../components/ui.tsx";
import { api, type AuditEntry } from "../../lib/api.ts";

type Page = { items: AuditEntry[]; next_cursor: string | null };

function describe(entry: AuditEntry): string {
  const data = entry.after ?? entry.before ?? {};
  const label = ["name", "email", "role"].map((k) => data[k]).find((v) => typeof v === "string");
  return label ? String(label) : (entry.target_id ?? "");
}

/** The audit log page; `embedded` drops the page header (used as a Control tab). */
export function AuditLog({ embedded = false }: { embedded?: boolean }) {
  const pages = useInfiniteQuery({
    queryKey: ["audit"],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      api<Page>(
        `/api/v1/audit-logs?limit=50${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`,
      ),
    getNextPageParam: (last) => last.next_cursor,
  });
  const entries = pages.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      {embedded ? (
        <p className="text-sm text-muted">
          Who changed what, and when. Entries cannot be edited or deleted.
        </p>
      ) : (
        <PageHeader
          title="Audit log"
          question="Who changed what, and when? Entries cannot be edited or deleted."
        />
      )}
      <ErrorNote error={pages.error} />
      {pages.isPending ? (
        <Loading />
      ) : entries.length === 0 ? (
        <Empty title="No activity yet." />
      ) : (
        <Table head={["When (UTC)", "Who", "Action", "Subject"]}>
          {entries.map((e) => (
            <tr key={e.id}>
              <td className={`${cell} font-mono text-xs whitespace-nowrap text-muted tabular-nums`}>
                {e.created_at.slice(0, 19).replace("T", " ")}
              </td>
              <td className={cell}>{e.actor_email ?? "—"}</td>
              <td className={`${cell} font-mono text-xs`}>{e.action}</td>
              <td className={cell}>{describe(e)}</td>
            </tr>
          ))}
        </Table>
      )}
      {pages.hasNextPage && (
        <Button onClick={() => void pages.fetchNextPage()} disabled={pages.isFetchingNextPage}>
          Load more
        </Button>
      )}
    </div>
  );
}
