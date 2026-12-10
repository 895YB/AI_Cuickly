import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { Button, ErrorNote, Loading, TextInput } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { useSession } from "../lib/sessionContext.ts";
import { authConfigQuery } from "../lib/authConfig.ts";

export function Onboarding() {
  const config = useQuery(authConfigQuery);
  if (config.isPending) return <Loading />;
  if (config.data?.provider === "guest") return <NewDemoWorkspace />;
  return <CreateOrganization />;
}

/** Public demo: a guest who deleted their workspace can open a fresh one. */
function NewDemoWorkspace() {
  const session = useSession();
  const navigate = useNavigate();
  const open = useMutation({
    mutationFn: () => api<{ id: string }>("/api/v1/orgs/demo", { method: "POST", org: false }),
    onSuccess: async (org) => {
      session.selectOrg(org.id);
      await session.refresh();
      navigate("/app/overview", { replace: true });
    },
  });
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <div>
        <p className="text-xs tracking-[0.08em] text-muted uppercase">Live demo</p>
        <h1 className="mt-2 font-display text-4xl">Open a demo workspace</h1>
        <p className="mt-2 text-sm text-muted">
          This public demo shows sample data only. Each workspace is private to you.
        </p>
      </div>
      <ErrorNote error={open.error} />
      <Button
        variant="primary"
        className="justify-center"
        disabled={open.isPending}
        onClick={() => open.mutate()}
      >
        {open.isPending ? "Opening…" : "Open a demo workspace"}
      </Button>
    </main>
  );
}

function CreateOrganization() {
  const [name, setName] = useState("");
  const session = useSession();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () =>
      api<{ id: string }>("/api/v1/orgs", { method: "POST", body: { name }, org: false }),
    onSuccess: async (org) => {
      session.selectOrg(org.id);
      await session.refresh();
      navigate("/app/settings/members", { replace: true });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate();
  };
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-6">
      <div>
        <p className="text-xs tracking-[0.08em] text-muted uppercase">Step 1 of 1</p>
        <h1 className="mt-2 font-display text-4xl">Create your organization</h1>
        <p className="mt-2 text-sm text-muted">
          You will be its owner. Invite your team afterwards. If someone invited you, open the link
          they sent instead.
        </p>
      </div>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <TextInput
          label="Organization name"
          required
          minLength={2}
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Acme Inc."
        />
        <ErrorNote error={create.error} />
        <Button
          type="submit"
          variant="primary"
          className="justify-center"
          disabled={create.isPending}
        >
          {create.isPending ? "Creating…" : "Create organization"}
        </Button>
      </form>
      <button
        type="button"
        className="text-left text-sm text-muted underline-offset-4 hover:underline"
        onClick={() => void session.signOut()}
      >
        Signed in as {session.me?.email}. Sign out
      </button>
    </main>
  );
}
