import { MarketingFooter, MarketingNav } from "./home/Chrome.tsx";

const TITLES: Record<string, string> = {
  privacy: "Privacy policy",
  terms: "Terms of service",
  security: "Security",
  dpa: "Data processing agreement",
};

/** Placeholder: these documents are not written yet, and the page says so. */
export function Legal({ doc }: { doc: string }) {
  const title = TITLES[doc] ?? "Document";
  return (
    <div data-theme="paper" className="flex min-h-screen flex-col bg-page">
      <MarketingNav solid />
      <main id="content" className="mx-auto w-full max-w-2xl flex-1 px-6 pt-36 pb-24">
        <h1 className="display text-5xl">{title}</h1>
        <p className="mt-6 text-[0.9375rem] text-muted">
          This document is being written and will be published before Cairn is generally available.
          Until then, if you need it for an evaluation, ask us through the demo request form and
          we'll share the current draft.
        </p>
        {doc === "security" && (
          <p className="mt-4 text-[0.9375rem] text-muted">
            In short: Cairn collects usage and cost metadata only, never prompts, responses or
            source code; each organization's data is isolated in the database with row-level
            security; and every change is recorded in an append-only audit log.
          </p>
        )}
      </main>
      <MarketingFooter />
    </div>
  );
}
