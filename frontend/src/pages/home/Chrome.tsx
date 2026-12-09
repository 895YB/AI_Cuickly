import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Wordmark } from "../../components/Logo.tsx";

const NAV_LINKS = [
  { href: "/#chapters", label: "Product" },
  { href: "/#how", label: "How it works" },
  { href: "/#security", label: "Security" },
  { href: "/#partners", label: "Design partners" },
];

/** Transparent over the hero, a solid graphite bar after 80px of scroll. */
export function MarketingNav({ solid = false }: { solid?: boolean }) {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 80);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  const filled = solid || scrolled;
  return (
    <>
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:rounded-[2px] focus:bg-[#C8F25A] focus:px-3 focus:py-2 focus:text-[#0B0D10]"
      >
        Skip to content
      </a>
      <header
        data-theme="dark"
        className={`fixed inset-x-0 top-0 z-50 transition-colors duration-200 ${filled ? "border-b border-line bg-page" : "bg-transparent"}`}
      >
        <nav
          aria-label="Primary"
          className="mx-auto flex h-16 max-w-[1200px] items-center gap-6 px-6"
        >
          <Link to="/" aria-label="Cairn home">
            <Wordmark />
          </Link>
          <ul className="hidden items-center gap-6 text-[0.8125rem] text-muted md:flex">
            {NAV_LINKS.map((l) => (
              <li key={l.href}>
                <a href={l.href} className="transition-colors hover:text-fg">
                  {l.label}
                </a>
              </li>
            ))}
          </ul>
          <div className="ml-auto flex items-center gap-2">
            <Link
              to="/login"
              className="inline-flex h-9 items-center px-3 text-[0.8125rem] text-fg hover:underline"
            >
              Sign in
            </Link>
            <a
              href="/#book"
              className="inline-flex h-9 items-center rounded-[2px] bg-accent px-3 text-[0.8125rem] font-medium text-on-accent hover:brightness-95"
            >
              Book a demo
            </a>
          </div>
        </nav>
      </header>
    </>
  );
}

const FOOTER = [
  {
    title: "Product",
    links: [
      ["Overview", "/#chapters"],
      ["How it works", "/#how"],
      ["Workspaces", "/#workspaces"],
      ["Design system", "/design"],
    ],
  },
  {
    title: "Company",
    links: [
      ["Design partners", "/#partners"],
      ["Contact", "/#book"],
    ],
  },
  {
    title: "Resources",
    links: [
      ["FAQ", "/#faq"],
      ["System status", "/status"],
    ],
  },
  {
    title: "Legal",
    links: [
      ["Privacy", "/privacy"],
      ["Terms", "/terms"],
      ["Security", "/security"],
      ["DPA", "/dpa"],
    ],
  },
] as const;

export function MarketingFooter() {
  return (
    <footer data-theme="dark" className="border-t border-line bg-page">
      <div className="mx-auto grid max-w-[1200px] grid-cols-2 gap-8 px-6 py-14 md:grid-cols-5">
        <div className="col-span-2 md:col-span-1">
          <Wordmark />
          <p className="mt-3 text-xs text-muted">AI Spend Intelligence. All amounts in USD.</p>
        </div>
        {FOOTER.map((col) => (
          <div key={col.title}>
            <h2 className="eyebrow mb-3">{col.title}</h2>
            <ul className="flex flex-col gap-2 text-[0.8125rem]">
              {col.links.map(([label, href]) => (
                <li key={href}>
                  {href.startsWith("/#") ? (
                    <a href={href} className="text-muted hover:text-fg">
                      {label}
                    </a>
                  ) : (
                    <Link to={href} className="text-muted hover:text-fg">
                      {label}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <p suppressHydrationWarning className="mx-auto max-w-[1200px] px-6 pb-10 text-xs text-muted">
        © {new Date().getUTCFullYear()} Cairn. Pre-release software.
      </p>
    </footer>
  );
}
