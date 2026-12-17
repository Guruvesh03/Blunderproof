export type ThemeMode = "walnut" | "paper";

const THEME_STORAGE_KEY = "blunderproof.theme";

export function getInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "paper" || saved === "walnut") {
      return saved;
    }
  } catch {
    // Ignore storage errors in restricted contexts.
  }
  return "walnut";
}

export function applyTheme(theme: ThemeMode): void {
  document.documentElement.setAttribute("data-theme", theme);
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}
