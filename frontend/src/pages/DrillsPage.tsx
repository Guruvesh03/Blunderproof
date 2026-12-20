import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { Link, useSearchParams } from "react-router-dom";
import { ChessBoardView } from "../components/ChessBoardView";
import { FocusShell } from "../components/FocusShell";
import {
  CountUpValue,
  SkeletonWorkspace,
  SpinnerIcon,
  StatusBanner,
} from "../components/MotionPrimitives";
import {
  consumeFocusHintShouldShow,
  readInitialFocusMode,
  toggleDocumentFullscreen,
  writeStoredFocusMode,
} from "../lib/focusMode";
import { isEditableTarget } from "../lib/scroll";
import {
  BROWSER_SINGLE_DEPTH,
  ENGINE_MODE,
  evaluatePositionUnified,
} from "../engine";
import {
  StepFirstIcon,
  StepLastIcon,
  StepNextIcon,
  StepPrevIcon,
} from "../components/Icons";
import {
  api,
  ApiError,
  type DrillAnswerResponse,
  type DrillCategoryCount,
  type DrillNextResponse,
  type DrillRecord,
} from "../lib/api";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import styles from "./DrillsPage.module.css";

const SESSION_LIMIT = 15;

const CATEGORY_LABELS: Record<string, string> = {
  missed_mate: "Missed mate",
  hung_piece: "Hung piece",
  ignored_threat: "Ignored threat",
  missed_capture: "Missed capture",
  walked_into_tactic: "Walked into tactic",
  back_rank: "Back rank",
  king_safety: "King safety",
  other: "Positional / other",
};

function formatCategory(cat: string): string {
  return CATEGORY_LABELS[cat] ?? cat.replace(/_/g, " ");
}

function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

function computeMedianMs(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) return sorted[mid];
  return Math.round((sorted[mid - 1] + sorted[mid]) / 2);
}

interface BestLineStep {
  fen: string;
  san: string | null;
  uci: string | null;
}

function buildBestLineSteps(startFen: string, uciMoves: string[]): BestLineStep[] {
  const steps: BestLineStep[] = [{ fen: startFen, san: null, uci: null }];
  try {
    const board = new Chess(startFen);
    for (const uci of uciMoves.slice(0, 10)) {
      if (uci.length < 4) break;
      const mv = board.move({
        from: uci.slice(0, 2),
        to: uci.slice(2, 4),
        promotion: uci.length > 4 ? uci[4] : undefined,
      });
      if (!mv) break;
      steps.push({
        fen: board.fen(),
        san: mv.san,
        uci,
      });
    }
  } catch {
    // Keep partial valid prefix steps.
  }
  return steps;
}

interface SessionAttempt {
  drillId: number;
  category: string;
  accepted: boolean;
  verdict: "correct" | "slow" | "wrong";
  timeMs: number;
}

type DrillStage = "loading" | "solving" | "result" | "summary" | "empty";

interface DrillsPageProps {
  theme: ThemeMode;
}

export function DrillsPage({ theme }: DrillsPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeCategory = searchParams.get("category") || "";

  const [stage, setStage] = useState<DrillStage>("loading");
  const [queueMeta, setQueueMeta] = useState<DrillNextResponse | null>(null);
  const [drill, setDrill] = useState<DrillRecord | null>(null);
  const [answer, setAnswer] = useState<DrillAnswerResponse | null>(null);
  const [replayIndex, setReplayIndex] = useState(0);

  const [timeLimitSeconds, setTimeLimitSeconds] = useState(10);
  const [untimed, setUntimed] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const drillStartedAtRef = useRef<number>(0);
  const focusContainerRef = useRef<HTMLDivElement | null>(null);
  const [focusMode, setFocusMode] = useState<boolean>(() => readInitialFocusMode(searchParams));
  const [showEscHint, setShowEscHint] = useState(false);

  const setFocusEnabled = useCallback(
    (next: boolean) => {
      setFocusMode(next);
      writeStoredFocusMode(next);
      if (next) setShowEscHint(consumeFocusHintShouldShow());
      setSearchParams(
        (prev) => {
          const copy = new URLSearchParams(prev);
          if (next) copy.set("focus", "1");
          else copy.delete("focus");
          return copy;
        },
        { replace: true }
      );
    },
    [setSearchParams]
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (isEditableTarget(event.target)) return;
      if (event.key === "z" || event.key === "Z") {
        event.preventDefault();
        setFocusEnabled(!focusMode);
      } else if (event.key === "Escape") {
        if (document.fullscreenElement) {
          event.preventDefault();
          void document.exitFullscreen?.().catch(() => {});
        } else if (focusMode) {
          event.preventDefault();
          setFocusEnabled(false);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focusMode, setFocusEnabled]);

  const [sessionAttempts, setSessionAttempts] = useState<SessionAttempt[]>([]);
  const [seenIds, setSeenIds] = useState<number[]>([]);

  const [submitting, setSubmitting] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  // Load drill timer preference from backend settings once.
  useEffect(() => {
    api
      .getSettings()
      .then((s) => {
        if (s.drill_time_seconds === 0) {
          setTimeLimitSeconds(10);
          setUntimed(true);
        } else if (s.drill_time_seconds > 0) {
          setTimeLimitSeconds(s.drill_time_seconds);
        }
      })
      .catch(() => {
        // Keep default 10s.
      });
  }, []);

  const loadNextDrill = useCallback(
    async (category: string, exclude: number[], attemptsCount: number) => {
      if (attemptsCount >= SESSION_LIMIT) {
        setStage("summary");
        return;
      }
      setStage("loading");
      setError(null);
      try {
        const res = await api.getNextDrill(category || undefined, exclude);
        setQueueMeta(res);
        setAnswer(null);
        setReplayIndex(0);
        if (res.drill) {
          setDrill(res.drill);
          setElapsedMs(0);
          drillStartedAtRef.current = performance.now();
          setStage("solving");
        } else if (attemptsCount > 0) {
          setDrill(null);
          setStage("summary");
        } else {
          setDrill(null);
          setStage("empty");
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Failed to load drill.");
        setStage("empty");
      }
    },
    []
  );

  // Initial load or category URL change resets the session queue cleanly.
  useEffect(() => {
    setSessionAttempts([]);
    setSeenIds([]);
    setNotice(null);
    void loadNextDrill(activeCategory, [], 0);
  }, [activeCategory, loadNextDrill]);

  // Countdown tick while solving.
  useEffect(() => {
    if (stage !== "solving" || submitting) return;
    const interval = window.setInterval(() => {
      setElapsedMs(Math.max(0, Math.round(performance.now() - drillStartedAtRef.current)));
    }, 50);
    return () => window.clearInterval(interval);
  }, [stage, submitting]);

  const bestLineSteps = useMemo(() => {
    if (!drill || !answer) return [];
    const line =
      answer.best_line.length > 0
        ? answer.best_line
        : answer.best_uci
          ? [answer.best_uci]
          : [];
    return buildBestLineSteps(drill.fen, line);
  }, [drill, answer]);

  function handleCategorySelect(category: string) {
    const next = new URLSearchParams(searchParams);
    if (category) {
      next.set("category", category);
    } else {
      next.delete("category");
    }
    setSearchParams(next, { replace: false });
  }

  async function handleGenerateDrills() {
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.generateDrills();
      if (res.created > 0) {
        setNotice(`Generated ${res.created} new drills (${res.total_drills} total).`);
      } else {
        setNotice(
          res.total_drills > 0
            ? `All ${res.total_drills} drills from analyzed games are already in your deck.`
            : "No analyzed mistakes, blunders, or missed wins found yet. Analyze games first."
        );
      }
      setSessionAttempts([]);
      setSeenIds([]);
      await loadNextDrill(activeCategory, [], 0);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to generate drills.");
    } finally {
      setGenerating(false);
    }
  }

  function handleBoardDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (stage !== "solving" || submitting || !drill || !targetSquare || sourceSquare === targetSquare) {
      return false;
    }

    let uci = "";
    try {
      const board = new Chess(drill.fen);
      const moved = board.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: "q",
      });
      if (!moved) return false;
      uci = `${moved.from}${moved.to}${moved.promotion ?? ""}`;
    } catch {
      return false;
    }

    const timeMs = Math.max(100, Math.round(performance.now() - drillStartedAtRef.current));
    setElapsedMs(timeMs);
    void submitCandidateMove(drill, uci, timeMs);
    return true;
  }

  async function submitCandidateMove(currentDrill: DrillRecord, uci: string, timeMs: number) {
    setSubmitting(true);
    setError(null);
    try {
      const limitMs = untimed ? 0 : timeLimitSeconds * 1000;
      let evaluations: Array<{ fen: string; depth?: number; lines: import("../lib/api").EvalLine[] }> | undefined;
      if (ENGINE_MODE === "browser") {
        const boardAfter = new Chess(currentDrill.fen);
        boardAfter.move({
          from: uci.slice(0, 2),
          to: uci.slice(2, 4),
          promotion: uci.length > 4 ? uci[4] : undefined,
        });
        const afterEval = await evaluatePositionUnified(
          boardAfter.fen(),
          BROWSER_SINGLE_DEPTH,
          1
        );
        evaluations = [
          {
            fen: afterEval.fen,
            depth: afterEval.depth,
            lines: afterEval.lines,
          },
        ];
      }
      const res = await api.answerDrill(currentDrill.id, {
        move_uci: uci,
        time_ms: timeMs,
        time_limit_ms: limitMs,
        evaluations,
      });
      setAnswer(res);
      setReplayIndex(0);
      setStage("result");
      setSessionAttempts((prev) => [
        ...prev,
        {
          drillId: currentDrill.id,
          category: currentDrill.category,
          accepted: res.accepted,
          verdict: res.verdict,
          timeMs,
        },
      ]);
      setSeenIds((prev) =>
        prev.includes(currentDrill.id) ? prev : [...prev, currentDrill.id]
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to evaluate move.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleNextDrill() {
    void loadNextDrill(activeCategory, seenIds, sessionAttempts.length);
  }

  function handleRestartSession() {
    setSessionAttempts([]);
    setSeenIds([]);
    void loadNextDrill(activeCategory, [], 0);
  }

  const limitMs = timeLimitSeconds * 1000;
  const remainingMs = Math.max(0, limitMs - elapsedMs);
  const progressPct = untimed || limitMs <= 0 ? 100 : Math.max(0, (remainingMs / limitMs) * 100);
  const overTime = !untimed && limitMs > 0 && elapsedMs > limitMs;

  const activeReplayStep =
    stage === "result" && bestLineSteps[replayIndex] ? bestLineSteps[replayIndex] : null;
  const displayFen =
    activeReplayStep?.fen ??
    (stage === "result" && answer ? drill?.fen ?? "" : drill?.fen ?? "");
  const displayLastMoveUci =
    stage === "result" && activeReplayStep
      ? activeReplayStep.uci
      : drill?.previous_move_uci ?? null;
  const displayArrowUci =
    stage === "result" && replayIndex === 0 ? answer?.best_uci ?? null : null;

  const categories: DrillCategoryCount[] = queueMeta?.categories ?? [];
  const totalAll = queueMeta?.total_all_count ?? 0;

  // Session summary metrics
  const sessionStats = useMemo(() => {
    const count = sessionAttempts.length;
    const acceptedCount = sessionAttempts.filter((a) => a.accepted).length;
    const correctFast = sessionAttempts.filter((a) => a.verdict === "correct").length;
    const correctSlow = sessionAttempts.filter((a) => a.verdict === "slow").length;
    const wrongCount = sessionAttempts.filter((a) => a.verdict === "wrong").length;
    const accuracyPct = count > 0 ? (acceptedCount / count) * 100 : 0;
    const medianMs = computeMedianMs(sessionAttempts.map((a) => a.timeMs));
    const missedByCat: Record<string, number> = {};
    for (const item of sessionAttempts) {
      if (item.verdict === "wrong") {
        missedByCat[item.category] = (missedByCat[item.category] ?? 0) + 1;
      }
    }
    return {
      count,
      acceptedCount,
      correctFast,
      correctSlow,
      wrongCount,
      accuracyPct,
      medianMs,
      missedCategories: Object.entries(missedByCat).sort((a, b) => b[1] - a[1]),
    };
  }, [sessionAttempts]);

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Spaced repetition</span>
          <h1>Drills</h1>
          {queueMeta && (
            <p className={`mono ${styles.queueLine}`}>
              {queueMeta.due_count} due ({queueMeta.new_count} new) · {queueMeta.total_count} matching · Session{" "}
              {Math.min(
                stage === "result" || stage === "summary"
                  ? sessionAttempts.length
                  : sessionAttempts.length + (drill ? 1 : 0),
                SESSION_LIMIT
              )}{" "}
              / {SESSION_LIMIT}
            </p>
          )}
        </div>

        <div className={styles.headerActions}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setUntimed((u) => !u)}
          >
            {untimed ? "Mode: Untimed" : `Timer: ${timeLimitSeconds}s`}
          </button>
          <button
            type="button"
            className={focusMode ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
            onClick={() => setFocusEnabled(!focusMode)}
            title="Toggle Focus mode (Z)"
          >
            Focus
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={generating}
            onClick={() => void handleGenerateDrills()}
          >
            {generating ? "Generating..." : "Generate drills"}
          </button>
          {sessionAttempts.length > 0 && stage !== "summary" && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setStage("summary")}
            >
              End session
            </button>
          )}
        </div>
      </header>

      {notice && (
        <StatusBanner tone="info" onDismiss={() => setNotice(null)}>
          {notice}
        </StatusBanner>
      )}
      {error && (
        <StatusBanner tone="error" onDismiss={() => setError(null)}>
          {error}
        </StatusBanner>
      )}

      {totalAll > 0 && (
        <div className={styles.filterBar} role="group" aria-label="Drill categories">
          <button
            type="button"
            className={!activeCategory ? `${styles.filterToggle} ${styles.filterToggleActive}` : styles.filterToggle}
            onClick={() => handleCategorySelect("")}
          >
            All <span className="mono">({totalAll})</span>
          </button>
          {categories.map((cat) => {
            const selected = activeCategory === cat.category;
            return (
              <button
                key={cat.category}
                type="button"
                className={
                  selected ? `${styles.filterToggle} ${styles.filterToggleActive}` : styles.filterToggle
                }
                onClick={() => handleCategorySelect(cat.category)}
              >
                {formatCategory(cat.category)} <span className="mono">({cat.due}/{cat.total})</span>
              </button>
            );
          })}
        </div>
      )}

      {stage === "loading" ? (
        <SkeletonWorkspace />
      ) : stage === "empty" ? (
        <div className={`panel ${styles.emptyCard} bp-slide-up`}>
          {totalAll === 0 ? (
            <>
              <h2>No drills in your deck yet</h2>
              <p className={styles.bodyText}>
                Drills are extracted from your analyzed mistakes, blunders, and missed wins.
                Analyze games on the Games page first, then generate your drill deck.
              </p>
              <div className={styles.emptyActions}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={generating}
                  onClick={() => void handleGenerateDrills()}
                >
                  {generating ? "Generating..." : "Generate drills"}
                </button>
                <Link to="/games" className="btn btn-secondary btn-sm">
                  Go to Games
                </Link>
              </div>
            </>
          ) : (
            <>
              <h2>All caught up for now</h2>
              <p className={styles.bodyText}>
                {activeCategory
                  ? `No due drills remain in ${formatCategory(activeCategory)}.`
                  : "No drills are currently due."}
                {queueMeta?.next_due_at
                  ? ` Next scheduled review: ${new Date(queueMeta.next_due_at).toLocaleString()}.`
                  : ""}
              </p>
              <div className={styles.emptyActions}>
                {activeCategory && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleCategorySelect("")}
                  >
                    Show all categories
                  </button>
                )}
                <Link to="/games" className="btn btn-secondary btn-sm">
                  Return to Games
                </Link>
              </div>
            </>
          )}
        </div>
      ) : stage === "summary" ? (
        <div className={`panel ${styles.summaryCard} bp-slide-up`}>
          <div className={styles.summaryHeader}>
            <span className="section-label">Session complete</span>
            <h2>Drill summary</h2>
          </div>

          <div className={styles.summaryMetrics}>
            <div className={styles.metricCell}>
              <span className={styles.metricNumber}>
                <CountUpValue value={sessionStats.accuracyPct} decimals={0} suffix="%" />
              </span>
              <span className="section-label">Accuracy</span>
              <span className={`mono ${styles.muted}`}>
                {sessionStats.acceptedCount} / {sessionStats.count} solved
              </span>
            </div>
            <div className={styles.metricCell}>
              <span className={styles.metricNumber}>
                {sessionStats.medianMs !== null ? (
                  <CountUpValue
                    value={sessionStats.medianMs / 1000}
                    decimals={1}
                    suffix="s"
                  />
                ) : (
                  "—"
                )}
              </span>
              <span className="section-label">Median time</span>
              <span className={`mono ${styles.muted}`}>
                {sessionStats.correctFast} on time · {sessionStats.correctSlow} slow ·{" "}
                {sessionStats.wrongCount} wrong
              </span>
            </div>
          </div>

          <div className={styles.missedSection}>
            <span className="section-label">Categories missed</span>
            {sessionStats.missedCategories.length === 0 ? (
              <p className={styles.bodyText}>None missed in this session.</p>
            ) : (
              <ul className={styles.missedList}>
                {sessionStats.missedCategories.map(([cat, count]) => (
                  <li key={cat} className={styles.missedRow}>
                    <span>{formatCategory(cat)}</span>
                    <span className={`mono ${styles.muted}`}>{count} missed</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className={styles.emptyActions}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleRestartSession}
            >
              Start next session
            </button>
            <Link to="/patterns" className="btn btn-secondary btn-sm">
              Back to Patterns
            </Link>
          </div>
        </div>
      ) : drill && focusMode ? (
        <FocusShell
          containerRef={focusContainerRef}
          ariaLabel="Drill Focus mode"
          noEvalBar
          showEscHint={showEscHint}
          headerLeft={
            <>
              <span>{drill.opening_name || "Drill"}</span>
              {drill.opponent_username && <span>· vs {drill.opponent_username}</span>}
              <span className="mono">· {formatCategory(drill.category)}</span>
            </>
          }
          headerRight={
            <>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => toggleDocumentFullscreen(focusContainerRef.current)}
              >
                Fullscreen
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setFocusEnabled(false)}
              >
                Exit
              </button>
            </>
          }
          boardTop={
            <div className={styles.promptStrip}>
              <div className={styles.turnInfo}>
                <span
                  className={
                    drill.side_to_move === "white"
                      ? styles.colorSquareWhite
                      : styles.colorSquareBlack
                  }
                />
                <span className={styles.turnLabel}>
                  {drill.side_to_move === "white" ? "White to move" : "Black to move"}
                </span>
                <span className={`mono ${styles.muted}`}>
                  Move {drill.move_number} · Box {drill.box}
                </span>
              </div>
              {!untimed && (
                <span className={`mono ${overTime ? styles.timerTextOver : styles.timerText}`}>
                  {stage === "result" && answer
                    ? `${formatSeconds(answer.time_ms)}`
                    : overTime
                      ? `Over (${formatSeconds(elapsedMs)})`
                      : formatSeconds(remainingMs)}
                </span>
              )}
            </div>
          }
          board={
            <div style={{ width: "100%", height: "100%" }}>
              <ChessBoardView
                id="drill-focus-board"
                fen={displayFen}
                orientation={drill.side_to_move}
                lastMoveUci={displayLastMoveUci}
                bestMoveArrowUci={displayArrowUci}
                accentColor={bestArrowColor}
                allowDragging={stage === "solving" && !submitting}
                isCapture={Boolean(activeReplayStep?.san?.includes("x"))}
                onPieceDrop={handleBoardDrop}
              />
            </div>
          }
          controls={
            <>
              <span className={`mono ${styles.muted}`}>
                {drill.previous_move_san ? `Last: ${drill.previous_move_san}` : "Find best move"}
              </span>
              <div style={{ display: "flex", gap: "6px" }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setUntimed((u) => !u)}
                >
                  {untimed ? "Untimed" : `${timeLimitSeconds}s`}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setFocusEnabled(false)}
                >
                  Exit Focus
                </button>
              </div>
            </>
          }
          sideTop={
            <div style={{ padding: "12px 14px" }}>
              <span className="section-label">
                {stage === "solving" ? "Find the strongest move" : "Drill result"}
              </span>
              <p className={styles.bodyText} style={{ marginTop: "4px" }}>
                {stage === "solving"
                  ? submitting
                    ? "Evaluating your move at depth 12 with Stockfish..."
                    : "Drag a piece. Moves within 5 win% of best are accepted."
                  : answer?.verdict === "correct"
                    ? `Correct — moved to box ${answer.new_box}`
                    : answer?.verdict === "slow"
                      ? `Correct, over time — stays in box ${answer.new_box}`
                      : `Incorrect — moved to box ${answer?.new_box ?? 1}`}
              </p>
            </div>
          }
          sideMiddle={
            <div style={{ padding: "12px 14px", display: "flex", flexDirection: "column", gap: "10px" }}>
              {stage === "solving" ? (
                <ol className={styles.checklist}>
                  <li>What did their last move change?</li>
                  <li>What does my move leave undefended?</li>
                  <li>Any checks, captures or threats for either side?</li>
                </ol>
              ) : answer ? (
                <>
                  <div className={styles.answerGrid}>
                    <div>
                      <span className="section-label">Your answer</span>
                      <p className={`mono ${styles.answerMove}`}>
                        {answer.played_san}{" "}
                        <span className={styles.muted}>(-{answer.win_pct_loss.toFixed(1)} win%)</span>
                      </p>
                    </div>
                    <div>
                      <span className="section-label">Best move</span>
                      <p className={`mono ${styles.answerMove}`}>
                        {answer.best_san || answer.best_uci || "—"}
                      </p>
                    </div>
                  </div>
                  {answer.template_text && <p className={styles.bodyText}>{answer.template_text}</p>}
                  <div className={styles.resultActions}>
                    <Link
                      to={`/games/${answer.game_id}?ply=${answer.ply}`}
                      className="btn btn-secondary btn-sm"
                    >
                      Open in Review
                    </Link>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={handleNextDrill}
                    >
                      {sessionAttempts.length >= SESSION_LIMIT ? "View summary" : "Next drill"}
                    </button>
                  </div>
                </>
              ) : null}
            </div>
          }
        />
      ) : drill ? (
        <div className={styles.workspace}>
          <div className={styles.boardColumn}>
            <div className={styles.promptStrip}>
              <div className={styles.turnInfo}>
                <span
                  className={
                    drill.side_to_move === "white"
                      ? styles.colorSquareWhite
                      : styles.colorSquareBlack
                  }
                />
                <span className={styles.turnLabel}>
                  {drill.side_to_move === "white" ? "White to move" : "Black to move"}
                </span>
                <span className={`mono ${styles.muted}`}>
                  Move {drill.move_number} · Box {drill.box}
                </span>
              </div>

              <span className={styles.catLabel}>
                {formatCategory(drill.category)}
              </span>
            </div>

            {!untimed && (
              <div className={styles.timerWrap}>
                <div className={styles.timerTrack} aria-hidden="true">
                  <div
                    className={
                      overTime ? `${styles.timerFill} ${styles.timerFillOver}` : styles.timerFill
                    }
                    style={{ width: `${overTime ? 100 : progressPct}%` }}
                  />
                </div>
                <span className={`mono ${overTime ? styles.timerTextOver : styles.timerText}`}>
                  {stage === "result" && answer
                    ? `${formatSeconds(answer.time_ms)} elapsed`
                    : overTime
                      ? `Over time (${formatSeconds(elapsedMs)})`
                      : formatSeconds(remainingMs)}
                </span>
              </div>
            )}

            <div className={styles.boardFrame}>
              <ChessBoardView
                id="drill-board"
                fen={displayFen}
                orientation={drill.side_to_move}
                lastMoveUci={displayLastMoveUci}
                bestMoveArrowUci={displayArrowUci}
                accentColor={bestArrowColor}
                allowDragging={stage === "solving" && !submitting}
                isCapture={Boolean(activeReplayStep?.san?.includes("x"))}
                onPieceDrop={handleBoardDrop}
              />
            </div>

            <div className={styles.gameMetaFooter}>
              <span>{drill.opening_name || "Unclassified opening"}</span>
              {drill.opponent_username && <span>vs {drill.opponent_username}</span>}
              {drill.previous_move_san && (
                <span className="mono">Last move: {drill.previous_move_san}</span>
              )}
            </div>
          </div>

          <aside className={styles.sideColumn}>
            <div className={`panel ${styles.checklistCard}`}>
              <span className="section-label">Before you move</span>
              <ol className={styles.checklist}>
                <li>What did their last move change?</li>
                <li>What does my move leave undefended?</li>
                <li>Any checks, captures or threats for either side?</li>
              </ol>
            </div>

            {stage === "solving" ? (
              <div className={`panel ${styles.solveCard} bp-fade-in`}>
                <h2>Find the strongest move</h2>
                <p className={`${styles.bodyText} ${submitting ? styles.inlineStatus : ""}`}>
                  {submitting ? (
                    <>
                      <SpinnerIcon size={13} />
                      <span>Evaluating your move at depth 12 with Stockfish...</span>
                    </>
                  ) : (
                    "Drag a piece on the board. Moves within 5 win% of the engine top choice are accepted."
                  )}
                </p>
              </div>
            ) : answer ? (
              <div
                className={`panel ${styles.resultCard} ${
                  answer.verdict === "correct"
                    ? styles.resultCorrect
                    : answer.verdict === "slow"
                      ? styles.resultSlow
                      : styles.resultWrong
                } bp-slide-up`}
              >
                <div className={styles.verdictRow}>
                  <span className={styles.verdictTag}>
                    <span
                      className={styles.verdictDot}
                      style={{
                        backgroundColor:
                          answer.verdict === "correct"
                            ? "var(--cls-best)"
                            : answer.verdict === "slow"
                              ? "var(--cls-inaccuracy)"
                              : "var(--cls-blunder)",
                      }}
                    />
                    <span className={styles.verdictHeading}>
                      {answer.verdict === "correct"
                        ? `Correct — moved to box ${answer.new_box}`
                        : answer.verdict === "slow"
                          ? `Correct, over time — stays in box ${answer.new_box}`
                          : `Incorrect — moved to box ${answer.new_box}`}
                    </span>
                  </span>
                  <span className={`mono ${styles.muted}`}>
                    Next in {answer.interval_days}d
                  </span>
                </div>

                <div className={styles.answerGrid}>
                  <div>
                    <span className="section-label">Your answer</span>
                    <p className={`mono ${styles.answerMove}`}>
                      {answer.played_san}{" "}
                      <span className={styles.muted}>(-{answer.win_pct_loss.toFixed(1)} win%)</span>
                    </p>
                  </div>
                  <div>
                    <span className="section-label">Best move</span>
                    <p className={`mono ${styles.answerMove}`}>
                      {answer.best_san || answer.best_uci || "—"}
                    </p>
                  </div>
                </div>

                {bestLineSteps.length > 1 && (
                  <div className={styles.replayBox}>
                    <div className={styles.replayHeader}>
                      <span className="section-label">Engine line</span>
                      <div className={styles.replayControls}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={replayIndex === 0}
                          onClick={() => setReplayIndex(0)}
                          aria-label="Reset line"
                        >
                          <StepFirstIcon />
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={replayIndex === 0}
                          onClick={() => setReplayIndex((i) => Math.max(0, i - 1))}
                          aria-label="Previous ply"
                        >
                          <StepPrevIcon />
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={replayIndex >= bestLineSteps.length - 1}
                          onClick={() =>
                            setReplayIndex((i) => Math.min(bestLineSteps.length - 1, i + 1))
                          }
                          aria-label="Next ply"
                        >
                          <StepNextIcon />
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={replayIndex >= bestLineSteps.length - 1}
                          onClick={() => setReplayIndex(bestLineSteps.length - 1)}
                          aria-label="End of line"
                        >
                          <StepLastIcon />
                        </button>
                      </div>
                    </div>

                    <div className={styles.lineMoves}>
                      {bestLineSteps.slice(1).map((step, idx) => {
                        const stepNum = idx + 1;
                        const active = replayIndex === stepNum;
                        return (
                          <button
                            key={`${step.uci}-${stepNum}`}
                            type="button"
                            className={
                              active
                                ? `${styles.lineMoveBtn} ${styles.lineMoveBtnActive}`
                                : styles.lineMoveBtn
                            }
                            onClick={() => setReplayIndex(stepNum)}
                          >
                            {step.san}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className={styles.originBlock}>
                  {answer.played_in_game_san && (
                    <p className={`mono ${styles.muted}`}>
                      In game you played {answer.played_in_game_san}.
                    </p>
                  )}
                  {answer.template_text && (
                    <p className={styles.bodyText}>{answer.template_text}</p>
                  )}
                  {answer.coach_explanation && (
                    <div className={`${styles.coachBox} bp-fade-in`}>
                      <span className="section-label">Coach note</span>
                      <p className={styles.coachText}>
                        {answer.coach_explanation.explanation}
                      </p>
                      {answer.coach_explanation.lesson && (
                        <p className={styles.coachLesson}>
                          Lesson: {answer.coach_explanation.lesson}
                        </p>
                      )}
                    </div>
                  )}
                </div>

                <div className={styles.resultActions}>
                  <Link
                    to={`/games/${answer.game_id}?ply=${answer.ply}`}
                    className="btn btn-secondary btn-sm"
                  >
                    Open in Review
                  </Link>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={handleNextDrill}
                  >
                    {sessionAttempts.length >= SESSION_LIMIT
                      ? "View summary"
                      : "Next drill"}
                  </button>
                </div>
              </div>
            ) : null}
          </aside>
        </div>
      ) : null}
    </section>
  );
}
