/** Helpers for natural, abortable computer move pacing that respects reduced motion. */

export const DEFAULT_COMPUTER_DELAY_MIN_MS = 820;
export const DEFAULT_COMPUTER_DELAY_MAX_MS = 1220;

/** Return a slightly varied natural delay (820-1220ms) or 0ms under reduced motion. */
export function pickComputerMoveDelayMs(
  reducedMotion: boolean,
  minMs = DEFAULT_COMPUTER_DELAY_MIN_MS,
  maxMs = DEFAULT_COMPUTER_DELAY_MAX_MS
): number {
  if (reducedMotion) return 0;
  const lo = Math.max(0, minMs);
  const hi = Math.max(lo, maxMs);
  return Math.round(lo + Math.random() * (hi - lo));
}

/**
 * Wait `ms` milliseconds, resolving to `true` if completed or `false` if aborted early.
 * Guarantees timer and event-listener cleanup on cancellation.
 */
export function waitWithSignal(ms: number, signal?: AbortSignal): Promise<boolean> {
  if (signal?.aborted) return Promise.resolve(false);
  if (ms <= 0) return Promise.resolve(true);

  return new Promise<boolean>((resolve) => {
    let settled = false;
    const finish = (completed: boolean) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      resolve(completed);
    };
    const onAbort = () => finish(false);
    const timer = window.setTimeout(() => finish(true), ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}
