import { Component, type ErrorInfo, type ReactNode } from "react";
import { isChunkLoadError, reloadOnceForNewVersion } from "../lib/chunkReload.ts";

type Props = { children: ReactNode; resetKey?: string };
type State = { error: Error | null };

/** Last line of defence: a render error shows a recoverable page, never a blank screen.
 * A new resetKey (the path, in App) clears the error, so moving to another page recovers. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidUpdate(previous: Props) {
    if (this.state.error && previous.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (isChunkLoadError(error) && reloadOnceForNewVersion()) return;
    // Visible in the browser console and to any error tracker hooked onto console.error.
    console.error("Unhandled render error", error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = isChunkLoadError(error);
    return (
      <main
        role="alert"
        className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-4 px-6"
      >
        <h1 className="font-display text-4xl">
          {stale ? "A new version is available" : "Something went wrong"}
        </h1>
        <p className="text-[0.9375rem] text-muted">
          {stale
            ? "Cairn was updated while this page was open. Reload to continue."
            : "This page hit an unexpected error. Reloading usually fixes it; if it keeps happening, tell us what you were doing."}
        </p>
        <div className="flex gap-4">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex h-9 items-center rounded-[2px] bg-accent px-4 text-sm font-medium text-on-accent"
          >
            Reload
          </button>
          <a className="inline-flex h-9 items-center text-sm text-accent-text" href="/app">
            Go to the dashboard
          </a>
        </div>
      </main>
    );
  }
}
