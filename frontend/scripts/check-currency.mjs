// Fails the build if the INR currency sign or code appears in the built frontend.
// The product is USD-only (docs/phase-1/04-architecture.md §4).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const root = process.argv[2] ?? "dist";
const forbidden = [/\u20B9/, /["'`]INR["'`]/];
const hits = [];

function walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (/\.(js|css|html|json|svg)$/.test(name)) {
      const text = readFileSync(path, "utf8");
      for (const pattern of forbidden) if (pattern.test(text)) hits.push(`${path}: ${pattern}`);
    }
  }
}

walk(root);
if (hits.length) {
  console.error("Forbidden currency found:\n" + hits.join("\n"));
  process.exit(1);
}
console.log(`Currency check passed (${root}): USD only.`);
