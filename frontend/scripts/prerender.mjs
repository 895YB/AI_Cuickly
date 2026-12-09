/**
 * Pre-renders the marketing homepage into dist/index.html for fast first paint and SEO.
 * Every other route gets dist/app.html, the untouched client shell (nginx falls back to it).
 *
 * Optional: SITE_URL=https://example.com adds canonical/og:url tags and writes sitemap.xml.
 * Without it those are omitted rather than pointing at a guessed domain.
 */
import { readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");
const ssrDir = join(root, "dist-ssr");

const shell = readFileSync(join(dist, "index.html"), "utf8");
writeFileSync(
  join(dist, "app.html"),
  shell.replace("<!--head-extra-->", "").replace("<!--app-->", ""),
);

const { render } = await import(pathToFileURL(join(ssrDir, "entry-server.js")).href);
const html = render("/");

const site = (process.env.SITE_URL ?? "").replace(/\/$/, "");
const assets = readdirSync(join(dist, "assets"));
const font = (prefix) => assets.find((f) => f.startsWith(prefix) && f.endsWith(".woff2"));
const preloads = [font("geist-latin-wght-normal"), font("instrument-serif-latin-400-normal")]
  .filter(Boolean)
  .map((f) => `<link rel="preload" href="/assets/${f}" as="font" type="font/woff2" crossorigin />`);

const jsonLd = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "Cairn",
  applicationCategory: "BusinessApplication",
  operatingSystem: "Web",
  description:
    "AI spend intelligence: one USD ledger for every AI provider, seat and API key, with the evidence behind every number.",
  ...(site ? { url: site } : {}),
};
const head = [
  ...preloads,
  site ? `<link rel="canonical" href="${site}/" />` : "",
  site ? `<meta property="og:url" content="${site}/" />` : "",
  `<script type="application/ld+json">${JSON.stringify(jsonLd).replace(/</g, "\u003c")}</script>`,
]
  .filter(Boolean)
  .join("\n    ");

if (!shell.includes("<!--app-->")) throw new Error("index.html is missing the <!--app--> marker");
const page = shell.replace("<!--head-extra-->", head).replace("<!--app-->", html);
writeFileSync(join(dist, "index.html"), page);

if (site) {
  const urls = ["/", "/privacy", "/terms", "/security", "/dpa"];
  writeFileSync(
    join(dist, "sitemap.xml"),
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls
      .map((u) => `  <url><loc>${site}${u}</loc></url>`)
      .join("\n")}\n</urlset>\n`,
  );
}
rmSync(ssrDir, { recursive: true, force: true });
console.log(`Pre-rendered / (${Math.round(page.length / 1024)} KB HTML); app shell at app.html.`);
