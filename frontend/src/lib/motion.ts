import { useEffect, useRef, useState, type CSSProperties } from "react";

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia(REDUCED_MOTION_QUERY).matches;
}

/**
 * Subscribe to the user's prefers-reduced-motion setting.
 */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(prefersReducedMotion);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return undefined;
    }
    const mq = window.matchMedia(REDUCED_MOTION_QUERY);
    setReduced(mq.matches);

    const onChange = (event: MediaQueryListEvent) => {
      setReduced(event.matches);
    };
    mq.addEventListener("change", onChange);
    return () => {
      mq.removeEventListener("change", onChange);
    };
  }, []);

  return reduced;
}

interface UseCountUpOptions {
  durationMs?: number;
  startFromZero?: boolean;
}

/**
 * Smoothly interpolates a numeric metric when data loads or changes,
 * immediately snapping to the exact target under prefers-reduced-motion.
 */
export function useCountUp(
  target: number | null | undefined,
  options: UseCountUpOptions = {}
): number | null {
  const { durationMs = 340, startFromZero = true } = options;
  const reducedMotion = useReducedMotion();
  const [display, setDisplay] = useState<number | null>(target ?? null);
  const previousTargetRef = useRef<number | null>(null);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }

    if (target === null || target === undefined || !Number.isFinite(target)) {
      previousTargetRef.current = null;
      setDisplay(null);
      return undefined;
    }

    if (reducedMotion || durationMs <= 0) {
      previousTargetRef.current = target;
      setDisplay(target);
      return undefined;
    }

    const from =
      previousTargetRef.current !== null
        ? previousTargetRef.current
        : startFromZero
          ? 0
          : target;

    if (Math.abs(target - from) < 0.001) {
      previousTargetRef.current = target;
      setDisplay(target);
      return undefined;
    }

    const startedAt = performance.now();
    previousTargetRef.current = target;

    const tick = (now: number) => {
      const progress = Math.min(1, (now - startedAt) / durationMs);
      // Ease-out cubic matching --ease-study feel without overshoot.
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(from + (target - from) * eased);
      if (progress < 1) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        rafRef.current = null;
        setDisplay(target);
      }
    };

    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [target, durationMs, startFromZero, reducedMotion]);

  return display;
}

/**
 * Helper to supply a capped stagger index CSS variable to `.bp-stagger`.
 */
export function staggerStyle(index: number): CSSProperties {
  return { "--stagger-index": Math.min(Math.max(0, index), 8) } as CSSProperties;
}
