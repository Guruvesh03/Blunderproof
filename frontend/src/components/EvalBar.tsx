import styles from "./EvalBar.module.css";

interface EvalBarProps {
  whiteWinPct: number;
  evalLabel: string;
  orientation: "white" | "black";
}

export function EvalBar({ whiteWinPct, evalLabel, orientation }: EvalBarProps) {
  const clamped = Math.round(Math.max(2, Math.min(98, whiteWinPct)) * 10) / 10;
  const whiteFromTop = orientation === "black";

  return (
    <div className={styles.wrapper} aria-label={`Evaluation ${evalLabel}`}>
      <span className={`mono ${styles.label}`}>{evalLabel}</span>
      <div
        className={
          whiteFromTop ? `${styles.track} ${styles.trackFlipped}` : styles.track
        }
      >
        <div
          className={styles.whiteFill}
          style={{ height: `${clamped}%` }}
        />
      </div>
    </div>
  );
}
