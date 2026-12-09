import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { Button, ErrorNote, Loading, TextInput } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { useSession } from "../lib/sessionContext.ts";

function safeReturn(value: string | null): string {
  return value && value.startsWith("/") && !value.startsWith("//") ? value : "/app";
}

export function Login() {
  const [params] = useSearchParams();
  const returnTo = safeReturn(params.get("return_to"));
  const session = useSession();
  const config = useQuery({
    queryKey: ["auth-config"],
    queryFn: () => api<{ provider: "workos" | "dev" }>("/api/v1/auth/config", { org: false }),
  });

  if (session.me) return <Navigate to={returnTo} replace />;

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-8 px-6">
      <div>
        <p className="text-xs tracking-[0.08em] text-slate-400 uppercase">Cairn</p>
        <h1 className="mt-2 font-display text-4xl">Sign in</h1>
      </div>
      {config.isPending && <Loading />}
      <ErrorNote error={config.error} />
      {config.data?.provider === "workos" && (
        <Button
          variant="primary"
          className="justify-center"
          onClick={() =>
            window.location.assign(`/api/v1/auth/login?return_to=${encodeURIComponent(returnTo)}`)
          }
        >
          Continue to sign in
        </Button>
      )}
      {config.data?.provider === "dev" && <DevLogin returnTo={returnTo} />}
    </main>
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
      <p className="border-l-2 border-status-warning bg-status-warning/10 px-3 py-2 text-xs text-ink-100">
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
