/** A code chunk that no longer exists: the app was redeployed while this tab was open, and
 * the old hashed files are gone. Reloading fetches the new version. */
export function isChunkLoadError(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  return /dynamically imported module|Importing a module script failed|Loading chunk|preload CSS/i.test(
    error.message,
  );
}

const RELOAD_KEY = "cairn:chunk-reload";

/** Reload once per tab for a stale chunk; a second failure shows the error instead of looping. */
export function reloadOnceForNewVersion(): boolean {
  try {
    if (sessionStorage.getItem(RELOAD_KEY)) return false;
    sessionStorage.setItem(RELOAD_KEY, "1");
  } catch {
    return false; // storage blocked: let the user reload by hand
  }
  window.location.reload();
  return true;
}
