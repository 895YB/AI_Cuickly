import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { Button, ErrorNote, Loading, TextInput } from "../components/ui.tsx";
import { api, setOrgId } from "../lib/api.ts";
import { authConfigQuery } from "../lib/authConfig.ts";
import { useSession } from "../lib/sessionContext.ts";

function safeReturn(value: string | null): string {
  return value && value.startsWith("/") && !value.startsWith("//") ? value : "/app";
}

export function Login() {
  const [params] = useSearchParams();
  const returnTo = safeReturn(params.get("return_to"));
  const session = useSession();
  const config = useQuery(authConfigQuery);

  if (session.me) return <Navigate to={returnTo} replace />;

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-8 px-6">
      <div>
        <p className="text-xs tracking-[0.08em] text-muted uppercase">Cairn</p>
        <h1 className="mt-2 font-display text-4xl">
          {config.data?.provider === "guest" ? "Live demo" : "Sign in"}
        </h1>
      </div>
      {config.isPending && <Loading />}
      <ErrorNote error={config.error} />
      {config.data?.provider === "workos" && <EmailCodeLogin returnTo={returnTo} />}
      {config.data?.provider === "dev" && <DevLogin returnTo={returnTo} />}
      {config.data?.provider === "guest" && <GuestLogin hours={config.data.guest_ttl_hours ?? 4} />}
    </main>
  );
}

/**
 * Sign-in and sign-up on WorkOS's hosted page. It emails a six-digit code: to confirm a new
 * account's email (always), and to sign in without a password (Magic Auth, enabled in the
 * WorkOS dashboard; see docs/operations/staging.md).
 */
function EmailCodeLogin({ returnTo }: { returnTo: string }) {
  const go = (screen: "sign-in" | "sign-up") =>
    window.location.assign(
      `/api/v1/auth/login?screen=${screen}&return_to=${encodeURIComponent(returnTo)}`,
    );
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        Enter your work email on the next page. We email you a six-digit code to confirm it is you;
        it expires after 10 minutes. New accounts confirm their email with a code before they can
        sign in.
      </p>
      <Button variant="primary" className="justify-center" onClick={() => go("sign-in")}>
        Sign in with email
      </Button>
      <Button className="justify-center" onClick={() => go("sign-up")}>
        Create an account
      </Button>
    </div>
  );
}

/** Public demo: one click, no sign-up; a private workspace of labelled sample data. */
function GuestLogin({ hours }: { hours: number }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const start = useMutation({
    mutationFn: () => api<{ org_id: string }>("/api/v1/auth/guest", { method: "POST", org: false }),
    onSuccess: async (guest) => {
      setOrgId(guest.org_id);
      await queryClient.invalidateQueries({ queryKey: ["me"] });
      navigate("/app/overview", { replace: true });
    },
  });
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        Explore Cairn with a private demo workspace. Every figure is invented sample data, labelled
        DEMO, in US dollars. No sign-up, and no real provider can be connected. Your workspace and
        this temporary account are deleted after {hours} hours.
      </p>
      <ErrorNote error={start.error} />
      <Button
        variant="primary"
        className="justify-center"
        disabled={start.isPending}
        onClick={() => start.mutate()}
      >
        {start.isPending ? "Preparing your workspace…" : "Explore the live demo"}
      </Button>
    </div>
  );
}

function DevLogin({ returnTo }: { returnTo: string }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const login = useMutation({
    mutationFn: () =>
      api("/api/v1/auth/dev-login", {
        method: "POST",
        body: { email, name: name || null },
        org: false,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["me"] });
      navigate(returnTo, { replace: true });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate();
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <p className="border-l-2 border-warning bg-warning/10 px-3 py-2 text-xs text-fg">
        Local development sign-in. No password: anyone who can reach this server can sign in as any
        email. The server refuses this mode in staging and production.
      </p>
      <TextInput
        label="Work email"
        type="email"
        required
        autoComplete="email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <TextInput label="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} />
      <ErrorNote error={login.error} />
      <Button type="submit" variant="primary" className="justify-center" disabled={login.isPending}>
        {login.isPending ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
