/** Helpers for remembering Focus mode preference and first-entry hint. */

const FOCUS_STORAGE_KEY = "bp_focus_mode";
const FOCUS_HINT_KEY = "bp_focus_hint_seen";

export function readStoredFocusMode(): boolean {
  try {
    return window.localStorage.getItem(FOCUS_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeStoredFocusMode(enabled: boolean): void {
  try {
    window.localStorage.setItem(FOCUS_STORAGE_KEY, enabled ? "1" : "0");
  } catch {
    // Ignore storage quota/privacy failures.
  }
}

export function consumeFocusHintShouldShow(): boolean {
  try {
    if (window.localStorage.getItem(FOCUS_HINT_KEY) === "1") {
      return false;
    }
    window.localStorage.setItem(FOCUS_HINT_KEY, "1");
    return true;
  } catch {
    return false;
  }
}

export function readInitialFocusMode(searchParams: URLSearchParams): boolean {
  const param = searchParams.get("focus");
  if (param === "1") return true;
  if (param === "0") return false;
  return readStoredFocusMode();
}

export function toggleDocumentFullscreen(target: HTMLElement | null): void {
  if (!target) return;
  if (document.fullscreenElement) {
    void document.exitFullscreen?.().catch(() => {});
  } else if (target.requestFullscreen) {
    void target.requestFullscreen().catch(() => {});
  }
}
