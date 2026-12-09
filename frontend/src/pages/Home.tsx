import { Link } from "react-router";

/** Placeholder. The "Living Ledger" marketing homepage is built in Phase 4. */
export function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-6 px-6">
      <p className="text-xs tracking-[0.08em] text-slate-400 uppercase">AI Spend Intelligence</p>
      <h1 className="font-display text-5xl leading-[1.15] tracking-[-0.02em]">
        Know what every AI dollar buys.
      </h1>
      <p className="text-slate-400">
        Project scaffold (Phase 2). The product experience arrives in later phases.
      </p>
      <Link className="text-lime-400 underline-offset-4 hover:underline" to="/status">
        View system status →
      </Link>
    </main>
  );
}
