import type { ReactNode, RefObject } from "react";
import styles from "./FocusShell.module.css";

interface FocusShellProps {
  /** Ref attached to the root shell element so Fullscreen API targets it cleanly. */
  containerRef?: RefObject<HTMLDivElement | null>;
  headerLeft?: ReactNode;
  headerRight?: ReactNode;
  boardTop?: ReactNode;
  board: ReactNode;
  /** When true, omits the 22px eval-bar width allowance for screens without an eval bar. */
  noEvalBar?: boolean;
  boardBottom?: ReactNode;
  controls?: ReactNode;
  sideTop?: ReactNode;
  sideMiddle?: ReactNode;
  sideBottom?: ReactNode;
  /** Show discreet first-entry "Esc to exit" hint. */
  showEscHint?: boolean;
  ariaLabel?: string;
}

/**
 * Reusable 100dvh chess.com-style focus layout shell.
 * Pure layout container using design tokens only; page never scrolls.
 */
export function FocusShell({
  containerRef,
  headerLeft,
  headerRight,
  boardTop,
  board,
  noEvalBar = false,
  boardBottom,
  controls,
  sideTop,
  sideMiddle,
  sideBottom,
  showEscHint = false,
  ariaLabel = "Focus mode",
}: FocusShellProps) {
  return (
    <div
      ref={containerRef}
      className={styles.shell}
      role="region"
      aria-label={ariaLabel}
    >
      <div className={styles.leftColumn}>
        {(headerLeft || headerRight || showEscHint) && (
          <header className={styles.headerStrip}>
            <div className={styles.headerLeft}>{headerLeft}</div>
            <div className={styles.headerRight}>
              {showEscHint && <span className={styles.escHint}>Esc to exit</span>}
              {headerRight}
            </div>
          </header>
        )}

        <div className={styles.boardStage}>
          {boardTop && <div className={styles.playerSlot}>{boardTop}</div>}
          <div className={noEvalBar ? styles.boardOnlySlot : styles.boardSlot}>
            {board}
          </div>
          {boardBottom && <div className={styles.playerSlot}>{boardBottom}</div>}
        </div>

        {controls && <div className={styles.controlsSlot}>{controls}</div>}
      </div>

      <aside className={styles.rightColumn}>
        {sideTop && <div className={styles.sideTop}>{sideTop}</div>}
        {sideMiddle && <div className={styles.sideMiddle}>{sideMiddle}</div>}
        {sideBottom && <div className={styles.sideBottom}>{sideBottom}</div>}
      </aside>
    </div>
  );
}
