/** App theme: dark by default; "paper" for reading, reports and print. */
export type Theme = "dark" | "paper";
const KEY = "cairn.theme";

export function getTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === "paper" ? "paper" : "dark";
  } catch {
    return "dark";
  }
}

export function saveTheme(theme: Theme): void {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
}
