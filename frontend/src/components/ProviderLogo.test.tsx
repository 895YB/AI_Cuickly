import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { anyBrand, brandOf } from "../lib/brands.ts";
import { ProviderLogo, ProviderName } from "./ProviderLogo.tsx";
import { cell, Table } from "./ui.tsx";

describe("provider logos", () => {
  it.each([
    ["openai", "openai"],
    ["OpenAI", "openai"],
    ["GPT-6.2 Sol", "openai"],
    ["gpt-6-luna", "openai"],
    ["ChatGPT Plus", "openai"],
    ["anthropic", "anthropic"],
    ["Claude Opus 5.5", "anthropic"],
    ["claude-fable-5-2", "anthropic"],
    ["github_copilot", "githubcopilot"],
    ["GitHub Copilot", "githubcopilot"],
    ["Cursor", "cursor"],
  ])("%s gets the single-colour %s mark", (name, slug) => {
    const brand = brandOf(name);
    expect(brand?.kind).toBe("mark");
    expect(brand && brand.kind === "mark" && brand.slug).toBe(slug);
  });

  it.each([
    ["Google", "gemini-color"],
    ["Gemini 4 Carbon", "gemini-color"],
    ["gemini-3.8-flash", "gemini-color"],
    ["google_vertex", "vertexai-color"],
    ["Google Vertex AI", "vertexai-color"],
    ["Google Workspace (directory)", "google-color"],
    ["azure_openai", "azure-color"],
    ["Azure OpenAI", "azure-color"],
    ["AWS Bedrock", "bedrock-color"],
  ])("%s keeps its original colours (%s)", (name, file) => {
    const brand = brandOf(name);
    expect(brand?.kind).toBe("colour");
    expect(brand && brand.kind === "colour" && brand.file).toBe(file);
  });

  it.each(["Subscriptions", "Copilot CLI", "auto", "vscode", "Support Assistant", "Total"])(
    "%s has no logo",
    (name) => expect(brandOf(name)).toBeNull(),
  );

  it("marks are decorative; the name is always written beside them", () => {
    const { container } = render(<ProviderName provider="Anthropic" />);
    expect(container.querySelector('svg[data-logo="anthropic"]')).toHaveAttribute("aria-hidden");
    expect(container).toHaveTextContent("Anthropic");
    const openai = render(<ProviderLogo provider="openai" />).container;
    expect(openai.querySelector('svg[data-logo="openai"] path')).not.toBeNull();
    const gemini = render(<ProviderLogo provider="Google" />).container;
    const img = gemini.querySelector('img[data-logo="gemini-color"]');
    expect(img).toHaveAttribute("alt", "");
    expect(img?.getAttribute("src")).toBeTruthy();
  });

  it("keeps names aligned: a slot is reserved only when the list has logos", () => {
    expect(anyBrand(["Support Assistant", "Docs Summarizer"])).toBe(false);
    expect(anyBrand(["Subscriptions", "OpenAI"])).toBe(true);
    const bare = render(<ProviderName provider="Subscriptions" />).container;
    expect(bare.innerHTML).toBe("Subscriptions");
    const reserved = render(<ProviderName provider="Subscriptions" reserve />).container;
    expect(reserved.querySelector("span[aria-hidden]")).not.toBeNull();
  });
});

describe("table alignment", () => {
  it("a header sits over its column: right-aligned numbers get a right-aligned header", () => {
    const { getAllByRole } = render(
      <Table head={["Name", "Spend"]}>
        <tr>
          <td className={cell}>Anthropic</td>
          <td className={cell} style={{ textAlign: "right" }}>
            $1.00
          </td>
        </tr>
      </Table>,
    );
    const [name, spend] = getAllByRole("columnheader");
    expect(name?.style.textAlign).toBe("");
    expect(spend?.style.textAlign).toBe("right");
  });
});
