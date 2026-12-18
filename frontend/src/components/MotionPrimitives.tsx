import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useCountUp } from "../lib/motion";
import styles from "./MotionPrimitives.module.css";

interface CountUpValueProps {
  value: number | null | undefined;
  decimals?: number;
  suffix?: string;
  prefix?: string;
  fallback?: string;
  durationMs?: number;
}

export function CountUpValue({
  value,
  decimals = 0,
  suffix = "",
  prefix = "",
  fallback = "—",
  durationMs = 340,
}: CountUpValueProps) {
  const animated = useCountUp(value, { durationMs });
  if (animated === null || value === null || value === undefined || !Number.isFinite(value)) {
    return <>{fallback}</>;
  }
  return (
    <>
      {prefix}
      {animated.toFixed(decimals)}
      {suffix}
    </>
  );
}

interface SkeletonBlockProps {
  width?: string | number;
  height?: string | number;
  className?: string;
  style?: CSSProperties;
}

export function SkeletonBlock({
  width = "100%",
  height = 16,
  className = "",
  style,
}: SkeletonBlockProps) {
  return (
    <div
      aria-hidden="true"
      className={`bp-skeleton ${styles.skeletonBlock} ${className}`}
      style={{ width, height, ...style }}
    />
  );
}

export function SkeletonTable({ rows = 6 }: { rows?: number }) {
  return (
    <div className="panel bp-fade-in" aria-busy="true" aria-label="Loading table">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className={styles.skeletonRow}>
          <SkeletonBlock height={14} width="72%" />
          <SkeletonBlock height={14} width="84%" />
          <SkeletonBlock height={14} width={20} />
          <SkeletonBlock height={14} width="70%" />
          <SkeletonBlock height={14} width="90%" />
          <SkeletonBlock height={14} width="65%" />
          <SkeletonBlock height={14} width="78%" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonWorkspace() {
  return (
    <div className={`${styles.skeletonWorkspace} bp-fade-in`} aria-busy="true" aria-label="Loading board workspace">
      <div className={styles.skeletonBoardCol}>
        <SkeletonBlock height={34} />
        <div className={`bp-skeleton ${styles.skeletonBoard}`} />
        <SkeletonBlock height={34} />
        <SkeletonBlock height={124} />
      </div>
      <div className={styles.skeletonSideCol}>
        <div className={`panel ${styles.skeletonCard}`}>
          <SkeletonBlock height={12} width="35%" />
          <SkeletonBlock height={22} width="65%" />
          <SkeletonBlock height={160} />
        </div>
        <div className={`panel ${styles.skeletonCard}`}>
          <SkeletonBlock height={12} width="40%" />
          <SkeletonBlock height={18} width="85%" />
          <SkeletonBlock height={14} width="95%" />
          <SkeletonBlock height={14} width="76%" />
        </div>
      </div>
    </div>
  );
}

export function SkeletonAnalytics() {
  return (
    <div className={`${styles.skeletonPage} bp-fade-in`} aria-busy="true" aria-label="Loading analytics">
      <div className={styles.skeletonCardGrid}>
        {[0, 1, 2].map((i) => (
          <div key={i} className={`panel ${styles.skeletonCard}`}>
            <SkeletonBlock height={28} width="48%" />
            <SkeletonBlock height={11} width="70%" />
          </div>
        ))}
      </div>
      <div className={`panel ${styles.skeletonChart}`}>
        <SkeletonBlock height={12} width="28%" />
        <SkeletonBlock height={168} />
      </div>
      <SkeletonTable rows={4} />
    </div>
  );
}

export function SkeletonRouteView() {
  return (
    <div className={`${styles.skeletonPage} bp-fade-in`} aria-busy="true" aria-label="Loading view">
      <div className={styles.skeletonHeader}>
        <SkeletonBlock height={11} width={96} />
        <SkeletonBlock height={30} width={220} />
      </div>
      <SkeletonTable rows={5} />
    </div>
  );
}

interface AnimatedCollapseProps {
  open: boolean;
  children: ReactNode;
  className?: string;
}

/**
 * Smooth grid-row expand/collapse wrapper that keeps DOM layout predictable.
 */
export function AnimatedCollapse({ open, children, className = "" }: AnimatedCollapseProps) {
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = wrapRef.current as (HTMLDivElement & { inert?: boolean }) | null;
    if (el) {
      el.inert = !open;
    }
  }, [open]);

  return (
    <div
      ref={wrapRef}
      className={`bp-collapse-wrap ${className}`}
      data-open={open ? "true" : "false"}
      aria-hidden={!open}
    >
      <div className="bp-collapse-inner">{children}</div>
    </div>
  );
}

export type StatusTone = "info" | "success" | "warning" | "error";

interface StatusBannerProps {
  tone?: StatusTone;
  children: ReactNode;
  onDismiss?: () => void;
  className?: string;
}

export function StatusBanner({
  tone = "info",
  children,
  onDismiss,
  className = "",
}: StatusBannerProps) {
  const [closing, setClosing] = useState(false);

  useEffect(() => {
    setClosing(false);
  }, [children, tone]);

  function handleDismiss() {
    if (!onDismiss) return;
    setClosing(true);
    window.setTimeout(() => {
      onDismiss();
    }, 120);
  }

  const toneClass =
    tone === "success"
      ? styles.statusSuccess
      : tone === "warning"
        ? styles.statusWarning
        : tone === "error"
          ? styles.statusError
          : "";

  return (
    <div
      className={`panel ${styles.statusBanner} ${toneClass} ${closing ? "bp-fade-out" : "bp-slide-down"} ${className}`}
      role={tone === "error" ? "alert" : "status"}
    >
      <div className={styles.statusBody}>
        <span className={styles.statusDot} aria-hidden="true" />
        <div>{children}</div>
      </div>
      {onDismiss && (
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={handleDismiss}
        >
          Dismiss
        </button>
      )}
    </div>
  );
}

export function SpinnerIcon({ size = 13 }: { size?: number }) {
  return (
    <svg
      className={`bp-spin ${styles.spinner}`}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
    >
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeOpacity="0.25" strokeWidth="1.5" />
      <path d="M14 8a6 6 0 0 0-6-6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}
