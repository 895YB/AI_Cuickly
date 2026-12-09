import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  Button,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Select,
  Table,
  TextInput,
  cell,
} from "../../components/ui.tsx";
import { ROLE_LABELS, api, type Invitation, type Member, type Role } from "../../lib/api.ts";
import { can } from "../../lib/permissions.ts";
import { NoAccess } from "../../components/NoAccess.tsx";
import { useSession } from "../../lib/sessionContext.ts";

const ROLES = Object.keys(ROLE_LABELS) as Role[];

export function Members() {
  const session = useSession();
  const myRole = session.currentOrg?.role;
  const canRead = can(myRole, "members:read");
  const canWrite = can(myRole, "members:write");
  const queryClient = useQueryClient();
  const members = useQuery({
    queryKey: ["members"],
    queryFn: () => api<Member[]>("/api/v1/members"),
    enabled: canRead,
  });
  const invitations = useQuery({
    queryKey: ["invitations"],
    queryFn: () => api<Invitation[]>("/api/v1/invitations"),
    enabled: canRead,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["members"] });

  const changeRole = useMutation({
    mutationFn: ({ id, role }: { id: string; role: Role }) =>
      api(`/api/v1/members/${id}`, { method: "PATCH", body: { role } }),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/members/${id}`, { method: "DELETE" }),
    onSettled: refresh,
  });

  if (!canRead) return <NoAccess what="Members" />;

  return (
    <div className="flex max-w-5xl flex-col gap-8">
      <PageHeader
        title="Members"
        question="Who can access this organization, and what can they do?"
      />
      <ErrorNote error={members.error ?? changeRole.error ?? remove.error} />
      {members.isPending ? (
        <Loading />
      ) : (
        <Table head={["Member", "Role", "Joined", ""]}>
          {members.data?.map((m) => {
            const isMe = m.user_id === session.me?.id;
            const ownerLocked = m.role === "owner" && myRole !== "owner";
            return (
              <tr key={m.id}>
                <td className={cell}>
                  <div>{m.name ?? m.email}</div>
                  {m.name && <div className="text-xs text-muted">{m.email}</div>}
                </td>
                <td className={cell}>
                  {canWrite && !ownerLocked ? (
                    <select
                      aria-label={`Role for ${m.email}`}
                      className="h-8 rounded-[2px] border border-line bg-surface px-2"
                      value={m.role}
                      onChange={(e) =>
                        changeRole.mutate({ id: m.id, role: e.target.value as Role })
                      }
                    >
                      {ROLES.filter((r) => r !== "owner" || myRole === "owner").map((r) => (
                        <option key={r} value={r}>
                          {ROLE_LABELS[r]}
                        </option>
                      ))}
                    </select>
                  ) : (
                    ROLE_LABELS[m.role]
                  )}
                </td>
                <td className={`${cell} font-mono text-xs text-muted tabular-nums`}>
                  {m.created_at.slice(0, 10)}
                </td>
                <td className={`${cell} text-right`}>
                  {(isMe || (canWrite && !ownerLocked)) && (
                    <Button
                      variant="danger"
                      onClick={() => {
                        const prompt = isMe ? "Leave this organization?" : `Remove ${m.email}?`;
                        if (window.confirm(prompt)) remove.mutate(m.id);
                      }}
                    >
                      {isMe ? "Leave" : "Remove"}
                    </Button>
                  )}
                </td>
              </tr>
            );
          })}
        </Table>
      )}

      <section className="flex flex-col gap-4">
        <h2 className="text-lg">Invitations</h2>
        {canWrite && <InviteForm myRole={myRole} />}
        <ErrorNote error={invitations.error} />
        {invitations.data && invitations.data.length === 0 && <Empty title="No invitations yet." />}
        {invitations.data && invitations.data.length > 0 && (
          <Table head={["Email", "Role", "Status", "Expires", ""]}>
            {invitations.data.map((inv) => (
              <InvitationRow key={inv.id} inv={inv} canWrite={canWrite} />
            ))}
          </Table>
        )}
      </section>
    </div>
  );
}

function InviteForm({ myRole }: { myRole: Role | undefined }) {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [link, setLink] = useState<string | null>(null);
  const invite = useMutation({
    mutationFn: () =>
      api<{ accept_url: string }>("/api/v1/invitations", { method: "POST", body: { email, role } }),
    onSuccess: (data) => {
      setLink(data.accept_url);
      setEmail("");
      void queryClient.invalidateQueries({ queryKey: ["invitations"] });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setLink(null);
    invite.mutate();
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-3 border border-line p-4">
      <div className="grid gap-3 sm:grid-cols-[1fr_180px_auto] sm:items-end">
        <TextInput
          label="Email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {ROLES.filter((r) => r !== "owner" || myRole === "owner").map((r) => (
            <option key={r} value={r}>
              {ROLE_LABELS[r]}
            </option>
          ))}
        </Select>
        <Button type="submit" variant="primary" disabled={invite.isPending}>
          Create invitation
        </Button>
      </div>
      <ErrorNote error={invite.error} />
      {link && (
        <div className="text-sm">
          <p className="text-muted">
            Email sending is not set up yet. Send this link to the invitee yourself; it works once
            and expires in 7 days.
          </p>
          <div className="mt-2 flex gap-2">
            <input
              readOnly
              aria-label="Invitation link"
              className="h-9 flex-1 rounded-[2px] border border-line bg-page px-2 font-mono text-xs"
              value={link}
            />
            <Button onClick={() => void navigator.clipboard?.writeText(link)}>Copy</Button>
          </div>
        </div>
      )}
    </form>
  );
}

function InvitationRow({ inv, canWrite }: { inv: Invitation; canWrite: boolean }) {
  const queryClient = useQueryClient();
  const revoke = useMutation({
    mutationFn: () => api(`/api/v1/invitations/${inv.id}`, { method: "DELETE" }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["invitations"] }),
  });
  return (
    <tr>
      <td className={cell}>{inv.email}</td>
      <td className={cell}>{ROLE_LABELS[inv.role]}</td>
      <td className={cell}>{inv.status}</td>
      <td className={`${cell} font-mono text-xs text-muted tabular-nums`}>
        {inv.expires_at.slice(0, 10)}
      </td>
      <td className={`${cell} text-right`}>
        {canWrite && inv.status === "pending" && (
          <Button variant="danger" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
            Revoke
          </Button>
        )}
      </td>
    </tr>
  );
}
