import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { Button, ErrorNote, Loading } from "../components/ui.tsx";
import { ROLE_LABELS, api, type Role } from "../lib/api.ts";
import { useSession } from "../lib/sessionContext.ts";

type Lookup = { org_name: string; email: string; role: Role; status: string };

export function InviteAccept() {
  const { token = "" } = useParams();
  const session = useSession();
  const navigate = useNavigate();
  const lookup = useQuery({
    queryKey: ["invite", token],
    queryFn: () =>
      api<Lookup>("/api/v1/invitations/lookup", { method: "POST", body: { token }, org: false }),
    retry: false,
  });
  const accept = useMutation({
    mutationFn: () =>
      api<{ id: string }>("/api/v1/invitations/accept", {
        method: "POST",
        body: { token },
        org: false,
      }),
    onSuccess: async (org) => {
      session.selectOrg(org.id);
      await session.refresh();
      navigate("/app", { replace: true });
    },
  });

  const invite = lookup.data;
  const wrongAccount =
    invite && session.me && invite.email.toLowerCase() !== session.me.email.toLowerCase();
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <h1 className="font-display text-4xl">Join an organization</h1>
      {lookup.isPending && <Loading label="Checking your invitation…" />}
      <ErrorNote error={lookup.error} />
      {invite && (
        <>
          <p className="text-sm text-slate-400">
            You were invited to <strong className="text-ink-100">{invite.org_name}</strong> as{" "}
            <strong className="text-ink-100">{ROLE_LABELS[invite.role]}</strong> ({invite.email}).
          </p>
          {invite.status !== "pending" && (
            <ErrorNote error={new Error(`This invitation is ${invite.status}.`)} />
          )}
          {wrongAccount && (
            <p role="alert" className="text-sm text-status-warning">
              You are signed in as {session.me?.email}. Sign out and sign in as {invite.email} to
              accept.
            </p>
          )}
          <ErrorNote error={accept.error} />
          <div className="flex gap-3">
            <Button
              variant="primary"
              disabled={invite.status !== "pending" || !!wrongAccount || accept.isPending}
              onClick={() => accept.mutate()}
            >
              Accept invitation
            </Button>
            {wrongAccount && <Button onClick={() => void session.signOut()}>Sign out</Button>}
          </div>
        </>
      )}
    </main>
  );
}
