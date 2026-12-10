import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isChunkLoadError, reloadOnceForNewVersion } from "../lib/chunkReload.ts";
import { ErrorBoundary } from "./ErrorBoundary.tsx";

function Boom({ error }: { error: Error }): never {
  throw error;
}

describe("ErrorBoundary", () => {
  const reload = vi.fn();

  beforeEach(() => {
    sessionStorage.clear();
    vi.spyOn(console, "error").mockImplementation(() => {});
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...window.location, reload },
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
    reload.mockReset();
  });

  it("shows a recoverable page instead of a blank screen", async () => {
    render(
      <ErrorBoundary>
        <Boom error={new Error("render failed")} />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("heading", { name: "Something went wrong" })).toBeInTheDocument();
    expect(screen.queryByText("render failed")).not.toBeInTheDocument(); // no internals shown
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalled();
  });

  it("recovers when the path changes", () => {
    const { rerender } = render(
      <ErrorBoundary resetKey="/a">
        <Boom error={new Error("x")} />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();
    rerender(
      <ErrorBoundary resetKey="/b">
        <p>Next page</p>
      </ErrorBoundary>,
    );
    expect(screen.getByText("Next page")).toBeInTheDocument();
  });

  it("reloads once for a chunk from an older deploy, then stops", () => {
    const stale = new TypeError("Failed to fetch dynamically imported module: /assets/Cost-old.js");
    render(
      <ErrorBoundary>
        <Boom error={stale} />
      </ErrorBoundary>,
    );
    expect(reload).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("heading", { name: "A new version is available" })).toBeInTheDocument();
    expect(reloadOnceForNewVersion()).toBe(false); // a second failure must not loop
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("recognises chunk load errors only", () => {
    expect(isChunkLoadError(new Error("Importing a module script failed."))).toBe(true);
    expect(isChunkLoadError(new Error("Cannot read properties of undefined"))).toBe(false);
    expect(isChunkLoadError("not an error")).toBe(false);
  });
});
