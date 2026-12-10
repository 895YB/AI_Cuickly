import type { MarkSlug } from "../assets/providerMarks.ts";

/** Colour logo files in assets/logos/ (each `<name>.svg`). */
export type ColourLogo =
  "gemini-color" | "google-color" | "vertexai-color" | "azure-color" | "bedrock-color";

/** Which logo a provider or model name gets (components/ProviderLogo.tsx). */
export type Brand =
  | { kind: "mark"; slug: MarkSlug; title: string }
  | { kind: "colour"; file: ColourLogo; title: string };

const mark = (slug: MarkSlug, title: string): Brand => ({ kind: "mark", slug, title });
const colour = (file: ColourLogo, title: string): Brand => ({ kind: "colour", file, title });

/** Provider keys ("google_vertex"), display names ("Google Vertex AI") and model names alike. */
export function brandOf(provider: string): Brand | null {
  const k = provider.toLowerCase().replace(/[^a-z0-9]/g, "");
  if (k.startsWith("azure")) return colour("azure-color", "Azure");
  if (k.startsWith("aws") || k.includes("bedrock"))
    return colour("bedrock-color", "Amazon Bedrock");
  if (k.startsWith("openai") || k.startsWith("chatgpt") || k.startsWith("gpt"))
    return mark("openai", "OpenAI");
  if (k.startsWith("anthropic") || k.startsWith("claude")) return mark("anthropic", "Anthropic");
  if (k.includes("vertex") || k.startsWith("googlecloud"))
    return colour("vertexai-color", "Vertex AI");
  if (k.includes("workspace")) return colour("google-color", "Google");
  if (k.startsWith("google") || k.startsWith("gemini")) return colour("gemini-color", "Gemini");
  if (k.startsWith("githubcopilot") || k === "copilot")
    return mark("githubcopilot", "GitHub Copilot");
  if (k.startsWith("cursor")) return mark("cursor", "Cursor");
  return null;
}

/** True when any of the names has a logo: tables then keep a logo slot on every row. */
export function anyBrand(names: string[]): boolean {
  return names.some((n) => brandOf(n) !== null);
}
