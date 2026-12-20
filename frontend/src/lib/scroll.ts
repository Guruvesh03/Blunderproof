/** Scroll and keyboard helpers that keep focus and scroll confined to inner containers. */

/**
 * Scroll `container` vertically (only changing `container.scrollTop`) so `row`
 * is visible using nearest alignment. Never calls `scrollIntoView` and never
 * touches `window.scrollY`.
 */
export function scrollRowWithin(
  container: HTMLElement | null | undefined,
  row: HTMLElement | null | undefined
): boolean {
  if (!container || !row) return false;

  const containerRect = container.getBoundingClientRect();
  const rowRect = row.getBoundingClientRect();

  // Compute row top/bottom relative to container's visible viewport box.
  const rowTopInContainer = rowRect.top - containerRect.top + container.scrollTop;
  const rowBottomInContainer = rowTopInContainer + rowRect.height;

  const viewTop = container.scrollTop;
  const viewBottom = viewTop + container.clientHeight;

  let nextScrollTop: number | null = null;
  if (rowTopInContainer < viewTop) {
    nextScrollTop = Math.max(0, rowTopInContainer);
  } else if (rowBottomInContainer > viewBottom) {
    nextScrollTop = Math.max(0, rowBottomInContainer - container.clientHeight);
  }

  if (nextScrollTop === null || nextScrollTop === container.scrollTop) {
    return false;
  }

  container.scrollTop = nextScrollTop;
  return true;
}

/** True when the keyboard event originated from a text input, select, or editable node. */
export function isEditableTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = (el.tagName || "").toUpperCase();
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    Boolean(el.isContentEditable)
  );
}

/** True when a button (or role="button") currently holds focus so Space shouldn't double-fire. */
export function isButtonTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = (el.tagName || "").toUpperCase();
  if (tag === "BUTTON") return true;
  return typeof el.getAttribute === "function" && el.getAttribute("role") === "button";
}

export interface ReviewKeyOptions {
  disabledForExplore?: boolean;
  isPreview?: boolean;
  isFocusMode?: boolean;
  isFullscreen?: boolean;
  onFlip: () => void;
  onToggleFocus: () => void;
  onExitFullscreen: () => void;
  onExitFocus: () => void;
  onExitPreview: () => void;
  onPreviewPrev: () => void;
  onPreviewNext: () => void;
  onToggleAutoPlay: () => void;
  onPrevPly: () => void;
  onNextPly: () => void;
  onFirstPly: () => void;
  onLastPly: () => void;
  onPrevKeyMoment: () => void;
  onNextKeyMoment: () => void;
}

/**
 * Shared keydown handler for Review mode. Returns true if the key was handled
 * (and `preventDefault()` was called).
 */
export function handleReviewKeyDown(
  event: KeyboardEvent,
  opts: ReviewKeyOptions
): boolean {
  if (isEditableTarget(event.target)) {
    return false;
  }

  const key = event.key;

  if (key === "Escape") {
    if (opts.isFullscreen) {
      event.preventDefault();
      opts.onExitFullscreen();
      return true;
    }
    if (opts.isFocusMode) {
      event.preventDefault();
      opts.onExitFocus();
      return true;
    }
    if (opts.isPreview) {
      event.preventDefault();
      opts.onExitPreview();
      return true;
    }
    return false;
  }

  if (key === "f" || key === "F") {
    event.preventDefault();
    opts.onFlip();
    return true;
  }

  if (key === "z" || key === "Z") {
    event.preventDefault();
    opts.onToggleFocus();
    return true;
  }

  if (opts.isPreview) {
    if (key === "ArrowLeft") {
      event.preventDefault();
      opts.onPreviewPrev();
      return true;
    }
    if (key === "ArrowRight") {
      event.preventDefault();
      opts.onPreviewNext();
      return true;
    }
    return false;
  }

  if (opts.disabledForExplore) {
    return false;
  }

  if (key === " ") {
    if (isButtonTarget(event.target)) {
      return false;
    }
    event.preventDefault();
    opts.onToggleAutoPlay();
    return true;
  }

  if (key === "n" || key === "N") {
    event.preventDefault();
    opts.onNextKeyMoment();
    return true;
  }
  if (key === "p" || key === "P") {
    event.preventDefault();
    opts.onPrevKeyMoment();
    return true;
  }
  if (key === "ArrowLeft") {
    event.preventDefault();
    opts.onPrevPly();
    return true;
  }
  if (key === "ArrowRight") {
    event.preventDefault();
    opts.onNextPly();
    return true;
  }
  if (key === "Home") {
    event.preventDefault();
    opts.onFirstPly();
    return true;
  }
  if (key === "End") {
    event.preventDefault();
    opts.onLastPly();
    return true;
  }

  return false;
}
