export type ThemeMode = "midnight" | "frost";

const THEME_STORAGE_KEY = "blunderproof.theme";

const LEGACY_THEME_MAP: Record<string, ThemeMode> = {
  midnight: "midnight",
  walnut: "midnight",
  obsidian: "midnight",
  frost: "frost",
  paper: "frost",
  ivory: "frost",
};

export function getInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved) {
      const normalized = saved.trim().toLowerCase();
      if (normalized in LEGACY_THEME_MAP) {
        return LEGACY_THEME_MAP[normalized];
      }
    }
  } catch {
    // Ignore storage errors in restricted contexts.
  }
  return "midnight";
}

export function applyTheme(theme: ThemeMode): void {
  document.documentElement.setAttribute("data-theme", theme);
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (meta) {
    const computedBg = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
    if (computedBg) {
      meta.setAttribute("content", computedBg);
    } else {
      meta.setAttribute("content", theme === "frost" ? "#F0F2F5" : "#090C12");
    }
  }
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

export function resolveCssColor(varName: string): string {
  if (typeof window === "undefined") {
    return "";
  }
  return getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
}
