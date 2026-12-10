import type { MarkSlug } from "../assets/providerMarks.ts";

/** Which logo a provider or model name gets (components/ProviderLogo.tsx). */
export type Brand =
  | { kind: "mark"; slug: MarkSlug; title: string }
  | { kind: "tile"; file: string; letters: string; title: string };

/** Provider keys ("google_vertex") and display names ("Google Vertex AI") alike. */
export function brandOf(provider: string): Brand | null {
  const k = provider.toLowerCase().replace(/[^a-z0-9]/g, "");
  if (k.startsWith("azure")) return { kind: "tile", file: "azure", letters: "Az", title: "Azure" };
  if (k.startsWith("aws") || k.includes("bedrock"))
    return { kind: "tile", file: "aws", letters: "aws", title: "AWS" };
  if (k.startsWith("openai") || k.startsWith("chatgpt") || k.startsWith("gpt"))
    return { kind: "tile", file: "openai", letters: "OA", title: "OpenAI" };
  if (k.startsWith("anthropic") || k.startsWith("claude"))
    return { kind: "mark", slug: "anthropic", title: "Anthropic" };
  if (k.includes("vertex") || k.startsWith("googlecloud"))
    return { kind: "mark", slug: "googlecloud", title: "Google Cloud" };
  if (k.includes("workspace")) return { kind: "mark", slug: "google", title: "Google" };
  if (k.startsWith("google") || k.startsWith("gemini"))
    return { kind: "mark", slug: "googlegemini", title: "Google Gemini" };
  if (k.startsWith("githubcopilot") || k === "copilot")
    return { kind: "mark", slug: "githubcopilot", title: "GitHub Copilot" };
  if (k.startsWith("cursor")) return { kind: "mark", slug: "cursor", title: "Cursor" };
  return null;
}

/** True when any of the names has a logo: tables then keep a logo slot on every row. */
export function anyBrand(names: string[]): boolean {
  return names.some((n) => brandOf(n) !== null);
}
