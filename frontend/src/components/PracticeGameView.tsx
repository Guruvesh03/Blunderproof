import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { ENGINE_MODE, evaluatePositionUnified } from "../engine";
import {
  api,
  ApiError,
  type PracticeCoachMove,
  type PracticeDifficulty,
  type PracticeMoveRecord,
  type PracticeSession,
  type PracticeVariation,
  type PrecomputedEvalUpload,
} from "../lib/api";
import { pickComputerMoveDelayMs, waitWithSignal } from "../lib/computerDelay";
import { useReducedMotion } from "../lib/motion";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import styles from "../pages/PracticePage.module.css";
import { ChessBoardView } from "./ChessBoardView";
import { FlipIcon } from "./Icons";
import { CountUpValue, SpinnerIcon } from "./MotionPrimitives";

interface PracticeGameViewProps {
  initialSession: PracticeSession;
  theme: ThemeMode;
  difficulties: PracticeDifficulty[];
  onSessionChange: (sess: PracticeSession) => void;
  onExitToHub: () => void;
}

interface PendingPromotion {
  from: string;
  to: string;
}

interface DelayedBoardOverlay {
  fen: string;
  moves: PracticeMoveRecord[];
  sideToMove: "white" | "black";
}

const STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export function PracticeGameView({
  initialSession,
  theme,
  difficulties,
  onSessionChange,
  onExitToHub,
}: PracticeGameViewProps) {
  const reducedMotion = useReducedMotion();
  const [session, setSession] = useState<PracticeSession>(initialSession);
  const [variations, setVariations] = useState<PracticeVariation[]>([]);
  const [flipped, setFlipped] = useState(false);
  const [previewPly, setPreviewPly] = useState<number | null>(null);
  const [previewFen, setPreviewFen] = useState<string | null>(null);
  const [pendingPromo, setPendingPromo] = useState<PendingPromotion | null>(null);

  const [submittingMove, setSubmittingMove] = useState(false);
  const [engineThinking, setEngineThinking] = useState(false);
  const [computerDelaying, setComputerDelaying] = useState(false);
  const [delayedOverlay, setDelayedOverlay] = useState<DelayedBoardOverlay | null>(null);
  const [engineError, setEngineError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Practice coaching feedback state
  const [coachNote, setCoachNote] = useState<PracticeCoachMove | null>(null);
  const [coachCollapsed, setCoachCollapsed] = useState(false);
  const [coachLoadingLlm, setCoachLoadingLlm] = useState(false);
  const [showCoachOnBoard, setShowCoachOnBoard] = useState(false);

  const engineAbortRef = useRef<AbortController | null>(null);
  const delayAbortRef = useRef<AbortController | null>(null);
  const coachAbortRef = useRef<AbortController | null>(null);
  const actionGenRef = useRef(0);
  const difficultiesRef = useRef<PracticeDifficulty[]>(difficulties);
  const reducedMotionRef = useRef(reducedMotion);
  const activeMoveBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    difficultiesRef.current = difficulties;
  }, [difficulties]);

  useEffect(() => {
    reducedMotionRef.current = reducedMotion;
  }, [reducedMotion]);

  const cancelPendingComputerWork = useCallback(() => {
    actionGenRef.current += 1;
    engineAbortRef.current?.abort();
    engineAbortRef.current = null;
    delayAbortRef.current?.abort();
    delayAbortRef.current = null;
    setEngineThinking(false);
    setComputerDelaying(false);
    setDelayedOverlay(null);
  }, []);

  const clearCoachNote = useCallback(() => {
    coachAbortRef.current?.abort();
    coachAbortRef.current = null;
    setCoachNote(null);
    setCoachCollapsed(false);
    setCoachLoadingLlm(false);
    setShowCoachOnBoard(false);
  }, []);

  useEffect(() => {
    return () => {
      cancelPendingComputerWork();
      coachAbortRef.current?.abort();
    };
  }, [cancelPendingComputerWork]);

  const scheduleDelayedForcedReveal = useCallback(
    async (
      target: PracticeSession,
      overlay: DelayedBoardOverlay
    ) => {
      const delayMs = pickComputerMoveDelayMs(reducedMotionRef.current);
      if (delayMs <= 0) {
        setSession(target);
        setPreviewPly(null);
        setPreviewFen(null);
        setDelayedOverlay(null);
        setComputerDelaying(false);
        onSessionChange(target);
        return;
      }

      delayAbortRef.current?.abort();
      const ctrl = new AbortController();
      delayAbortRef.current = ctrl;
      const gen = ++actionGenRef.current;

      setDelayedOverlay(overlay);
      setComputerDelaying(true);
      setPreviewPly(null);
      setPreviewFen(null);

      const completed = await waitWithSignal(delayMs, ctrl.signal);
      if (!completed || actionGenRef.current !== gen) {
        return;
      }

      setDelayedOverlay(null);
      setComputerDelaying(false);
      setSession(target);
      onSessionChange(target);
    },
    [onSessionChange]
  );

  // Scroll move list smoothly to latest/active move
  const visibleMovesLength = delayedOverlay ? delayedOverlay.moves.length : session.moves.length;
  useEffect(() => {
    activeMoveBtnRef.current?.scrollIntoView({
      block: "nearest",
      behavior: reducedMotion ? "auto" : "smooth",
    });
  }, [visibleMovesLength, previewPly, reducedMotion]);

  // Initialize/switch session (apply natural delay if Black starts against forced opening move 1)
  useEffect(() => {
    cancelPendingComputerWork();
    clearCoachNote();
    setFlipped(false);
    setPreviewPly(null);
    setPreviewFen(null);
    setPendingPromo(null);
    setEngineError(null);
    setActionError(null);
    setSession(initialSession);

    const startsWithForcedWhite =
      initialSession.user_side === "black" &&
      initialSession.moves.length === 1 &&
      initialSession.moves[0].source === "opening_forced";

    if (startsWithForcedWhite) {
      void scheduleDelayedForcedReveal(initialSession, {
        fen: STARTING_FEN,
        moves: [],
        sideToMove: "white",
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialSession.id]);

  useEffect(() => {
    let active = true;
    api
      .getPracticeVariations(session.family_id)
      .then((rows) => {
        if (active) setVariations(rows);
      })
      .catch(() => {
        // Non-blocking variation list load.
      });
    return () => {
      active = false;
    };
  }, [session.family_id]);

  const updateSession = useCallback(
    (next: PracticeSession) => {
      setDelayedOverlay(null);
      setComputerDelaying(false);
      setSession(next);
      setPreviewPly(null);
      setPreviewFen(null);
      onSessionChange(next);
    },
    [onSessionChange]
  );

  const requestMoveCoaching = useCallback(
    async (
      targetSession: PracticeSession,
      userMove: PracticeMoveRecord,
      useLlm = false
    ) => {
      if (targetSession.status === "completed" && !useLlm) {
        return;
      }
      coachAbortRef.current?.abort();
      const ctrl = new AbortController();
      coachAbortRef.current = ctrl;

      if (useLlm) {
        setCoachLoadingLlm(true);
      }

      try {
        let browserEvaluations: PrecomputedEvalUpload[] | undefined;
        if (ENGINE_MODE === "browser") {
          const [beforeEval, afterEval] = await Promise.all([
            evaluatePositionUnified(userMove.fen_before, 10, 2, ctrl.signal),
            evaluatePositionUnified(userMove.fen_after, 10, 1, ctrl.signal),
          ]);
          browserEvaluations = [
            { fen: userMove.fen_before, depth: 10, lines: beforeEval.lines },
            { fen: userMove.fen_after, depth: 10, lines: afterEval.lines },
          ];
        }

        const feedback = await api.coachPracticeMove(targetSession.id, {
          ply: userMove.ply,
          use_llm: useLlm,
          evaluations: browserEvaluations,
          signal: ctrl.signal,
        });

        if (ctrl.signal.aborted) return;

        if (feedback.should_coach) {
          setCoachNote(feedback);
          setCoachCollapsed(false);
          setShowCoachOnBoard(false);
        } else if (!useLlm) {
          // Keep board clean on good/excellent/best moves without deviations.
          setCoachNote(null);
          setShowCoachOnBoard(false);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        // Coaching is helpful-but-non-blocking; never disrupt gameplay on failure.
      } finally {
        if (coachAbortRef.current === ctrl) {
          setCoachLoadingLlm(false);
        }
      }
    },
    []
  );

  const triggerEngineTurn = useCallback(
    async (targetSession: PracticeSession) => {
      if (
        !targetSession.engine_turn_pending ||
        targetSession.status !== "free_play"
      ) {
        return;
      }

      engineAbortRef.current?.abort();
      const ctrl = new AbortController();
      engineAbortRef.current = ctrl;
      const gen = ++actionGenRef.current;

      setEngineThinking(true);
      setEngineError(null);

      const delayMs = pickComputerMoveDelayMs(reducedMotionRef.current);

      try {
        const engineTask = (async () => {
          let browserMoveUci: string | undefined;
          if (ENGINE_MODE === "browser") {
            const profile = difficultiesRef.current.find(
              (d) => d.id === targetSession.difficulty
            );
            const depth =
              targetSession.opponent_elo && targetSession.opponent_elo < 1500
                ? 6
                : targetSession.opponent_elo && targetSession.opponent_elo < 1850
                  ? 8
                  : profile?.depth ?? 8;
            const evalRes = await evaluatePositionUnified(
              targetSession.current_fen,
              depth,
              1,
              ctrl.signal
            );
            browserMoveUci = evalRes.lines[0]?.move_uci;
            if (!browserMoveUci) {
              throw new Error("Browser Stockfish returned no move.");
            }
          }
          return api.requestPracticeEngineMove(
            targetSession.id,
            targetSession.state_version,
            browserMoveUci,
            ctrl.signal
          );
        })();

        // Compute the move in parallel with the natural delay so responsiveness stays high.
        const [updated] = await Promise.all([
          engineTask,
          waitWithSignal(delayMs, ctrl.signal),
        ]);

        if (ctrl.signal.aborted || actionGenRef.current !== gen) {
          return;
        }
        updateSession(updated);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (actionGenRef.current !== gen) {
          return;
        }
        if (err instanceof ApiError && err.status === 409) {
          // Stale version: refresh authoritative state silently.
          api
            .getPracticeSession(targetSession.id)
            .then(updateSession)
            .catch(() => {});
          return;
        }
        setEngineError(
          err instanceof Error
            ? err.message
            : "Computer engine failed to produce a move. Retry when ready."
        );
      } finally {
        if (engineAbortRef.current === ctrl) {
          setEngineThinking(false);
        }
      }
    },
    [updateSession]
  );

  useEffect(() => {
    if (
      !computerDelaying &&
      session.engine_turn_pending &&
      session.status === "free_play"
    ) {
      void triggerEngineTurn(session);
    }
    return () => {
      engineAbortRef.current?.abort();
    };
  }, [
    session.id,
    session.state_version,
    session.engine_turn_pending,
    session.status,
    computerDelaying,
    triggerEngineTurn,
  ]);

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  const orientation: "white" | "black" = flipped
    ? session.user_side === "white"
      ? "black"
      : "white"
    : session.user_side;

  const isLiveView = previewPly === null && previewFen === null;
  const computerBusy = submittingMove || engineThinking || computerDelaying;

  async function commitMoveUci(moveUci: string) {
    if (computerBusy) return;
    setSubmittingMove(true);
    setActionError(null);
    setEngineError(null);
    setShowCoachOnBoard(false);

    const prevMoveCount = session.moves.length;
    try {
      const updated = await api.submitPracticeMove(
        session.id,
        moveUci,
        session.state_version
      );

      // Identify the user's newly submitted move and any immediate forced opening reply.
      const addedMoves = updated.moves.slice(prevMoveCount);
      const userMove = addedMoves.find((m) => m.color === updated.user_side) ?? null;
      const forcedReply =
        addedMoves.length >= 2 &&
        addedMoves[addedMoves.length - 1].source === "opening_forced"
          ? addedMoves[addedMoves.length - 1]
          : null;

      if (userMove && forcedReply) {
        // Show the user's move immediately, hold back the forced computer reply for a natural pause.
        const intermediateMoves = updated.moves.slice(0, updated.moves.length - 1);
        void scheduleDelayedForcedReveal(updated, {
          fen: userMove.fen_after,
          moves: intermediateMoves,
          sideToMove: updated.user_side === "white" ? "black" : "white",
        });
      } else {
        updateSession(updated);
      }

      // Trigger non-blocking coaching check for the user's move (deterministic/book first, zero LLM spam).
      if (userMove) {
        void requestMoveCoaching(updated, userMove, false);
      }
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not submit move."
      );
    } finally {
      setSubmittingMove(false);
    }
  }

  function handlePieceDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (
      !targetSquare ||
      !isLiveView ||
      computerBusy ||
      !session.is_user_turn
    ) {
      return false;
    }

    const board = new Chess(session.current_fen);
    const matchingPromos = board
      .moves({ verbose: true })
      .filter((m) => m.from === sourceSquare && m.to === targetSquare && m.promotion);

    if (matchingPromos.length > 0) {
      setPendingPromo({ from: sourceSquare, to: targetSquare });
      return false;
    }

    try {
      const mv = board.move({ from: sourceSquare, to: targetSquare });
      if (!mv) return false;
      void commitMoveUci(`${mv.from}${mv.to}`);
      return true;
    } catch {
      return false;
    }
  }

  async function handleDeviationAction(action: "retry" | "continue_free_play" | "restart") {
    cancelPendingComputerWork();
    clearCoachNote();
    setActionError(null);
    try {
      const updated = await api.resolvePracticeDeviation(
        session.id,
        action,
        session.state_version
      );
      if (
        action === "restart" &&
        updated.user_side === "black" &&
        updated.moves.length === 1 &&
        updated.moves[0].source === "opening_forced"
      ) {
        void scheduleDelayedForcedReveal(updated, {
          fen: STARTING_FEN,
          moves: [],
          sideToMove: "white",
        });
      } else {
        updateSession(updated);
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed resolving deviation.");
    }
  }

  async function handleRevealExpected() {
    try {
      const updated = await api.getPracticeSession(session.id, true);
      setSession(updated);
    } catch {
      // Ignore transient error.
    }
  }

  async function handleUndo() {
    cancelPendingComputerWork();
    clearCoachNote();
    setEngineError(null);
    setActionError(null);
    try {
      const updated = await api.undoPracticeMove(session.id);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Cannot undo right now.");
    }
  }

  async function handleRestart(variationId?: string) {
    cancelPendingComputerWork();
    clearCoachNote();
    setEngineError(null);
    setActionError(null);
    try {
      const updated = await api.restartPracticeSession(session.id, variationId);
      if (
        updated.user_side === "black" &&
        updated.moves.length === 1 &&
        updated.moves[0].source === "opening_forced"
      ) {
        void scheduleDelayedForcedReveal(updated, {
          fen: STARTING_FEN,
          moves: [],
          sideToMove: "white",
        });
      } else {
        updateSession(updated);
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to restart session.");
    }
  }

  async function handleResign() {
    cancelPendingComputerWork();
    setActionError(null);
    try {
      const updated = await api.resignPracticeSession(session.id);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to resign.");
    }
  }

  async function handleClaimDraw() {
    cancelPendingComputerWork();
    setActionError(null);
    try {
      const updated = await api.claimDrawPracticeSession(session.id);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Draw not available.");
    }
  }

  async function handleNextVariation() {
    cancelPendingComputerWork();
    clearCoachNote();
    try {
      const nextSess = await api.nextPracticeVariation(session.id);
      updateSession(nextSess);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed loading next variation."
      );
    }
  }

  function handleExit() {
    cancelPendingComputerWork();
    clearCoachNote();
    onExitToHub();
  }

  const effectiveMoves = delayedOverlay ? delayedOverlay.moves : session.moves;
  const effectiveCurrentFen = delayedOverlay ? delayedOverlay.fen : session.current_fen;
  const effectiveSideToMove = delayedOverlay ? delayedOverlay.sideToMove : session.side_to_move;

  const displayedMove =
    previewPly !== null
      ? effectiveMoves.find((m) => m.ply === previewPly) ?? null
      : effectiveMoves[effectiveMoves.length - 1] ?? null;

  const coachedMove = coachNote
    ? effectiveMoves.find((m) => m.ply === coachNote.ply) ?? null
    : null;

  const displayFen =
    showCoachOnBoard && coachedMove
      ? coachedMove.fen_before
      : previewFen
        ? previewFen
        : previewPly !== null
          ? displayedMove?.fen_after ?? effectiveCurrentFen
          : effectiveCurrentFen;

  const lastMoveUci =
    showCoachOnBoard || previewFen ? null : displayedMove?.uci ?? null;

  const bestMoveArrowUci =
    showCoachOnBoard && coachNote?.best_uci ? coachNote.best_uci : null;
  const highlightSquares =
    showCoachOnBoard && coachNote?.highlight_squares ? coachNote.highlight_squares : undefined;

  const moveRows: Array<{ moveNum: number; white?: PracticeMoveRecord; black?: PracticeMoveRecord }> = [];
  for (let i = 0; i < effectiveMoves.length; i += 2) {
    moveRows.push({
      moveNum: i / 2 + 1,
      white: effectiveMoves[i],
      black: effectiveMoves[i + 1],
    });
  }

  const progressPct =
    session.opening_total_plies > 0
      ? Math.min(100, Math.round((session.opening_ply_index / session.opening_total_plies) * 100))
      : 100;

  const isComputerThinkingNow = (engineThinking || computerDelaying) && !engineError && session.status !== "completed";

  const engineStatusLabel =
    session.status === "completed"
      ? `Game ended (${session.termination || "complete"})`
      : engineError
        ? "Engine unavailable"
        : computerDelaying
          ? "Thinking..."
          : engineThinking
            ? "Stockfish thinking..."
            : session.status === "in_opening"
              ? "Forced opening sequence"
              : session.status === "deviated"
                ? "Paused on deviation"
                : session.is_user_turn
                  ? "Stockfish ready · Your turn"
                  : "Computer turn pending";

  const topColor: "white" | "black" = orientation === "white" ? "black" : "white";
  const bottomColor: "white" | "black" = orientation === "white" ? "white" : "black";

  const computerDisplayLabel = session.opponent_elo
    ? `Computer · ${session.opponent_elo} ELO`
    : `Computer · ${session.difficulty_label}`;

  const currentOpeningNote =
    session.mode === "guided" && session.opening_ply_index < session.opening_total_plies
      ? session.opening_notes.find((n) => n.ply === session.opening_ply_index + 1)?.text
      : null;

  const minUndoPlies =
    session.user_side === "black" && session.opening_total_plies > 0 ? 1 : 0;
  const canUndoMove =
    session.status !== "completed" &&
    (session.status === "deviated" || effectiveMoves.length > minUndoPlies);

  const coachToneClass =
    coachNote?.classification === "blunder"
      ? styles.coachBlunder
      : coachNote?.classification === "mistake" || coachNote?.classification === "missed_win"
        ? styles.coachMistake
        : coachNote?.classification === "inaccuracy"
          ? styles.coachInaccuracy
          : styles.coachDeviation;

  const coachBadgeToneClass =
    coachNote?.classification === "blunder"
      ? styles.coachBadgeBlunder
      : coachNote?.classification === "mistake" || coachNote?.classification === "missed_win"
        ? styles.coachBadgeMistake
        : coachNote?.classification === "inaccuracy"
          ? styles.coachBadgeInaccuracy
          : "";

  const renderStripStatus = (stripColor: "white" | "black") => {
    const isComputerStrip = stripColor !== session.user_side;
    if (isComputerStrip && isComputerThinkingNow) {
      return (
        <span className={`${styles.thinkingStrip} bp-fade-in`} aria-live="polite">
          <span className={`bp-pulse ${styles.thinkingDot}`} aria-hidden="true" />
          <span>Thinking...</span>
        </span>
      );
    }
    if (effectiveSideToMove === stripColor && session.status !== "completed") {
      return <span className={`mono ${styles.turnStatus} bp-fade-in`}>To move</span>;
    }
    return null;
  };

  return (
    <div className={`${styles.gameWorkspace} bp-fade-in`}>
      <div className={styles.boardColumn}>
        <div className={styles.playerStrip}>
          <div className={styles.playerIdentity}>
            <span
              className={
                topColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
              }
            />
            <strong>
              {topColor === session.user_side ? `You (${topColor})` : computerDisplayLabel}
            </strong>
          </div>
          {renderStripStatus(topColor)}
        </div>

        <ChessBoardView
          id={`practice-board-${session.id}`}
          fen={displayFen}
          orientation={orientation}
          lastMoveUci={lastMoveUci}
          highlightSquares={highlightSquares}
          bestMoveArrowUci={bestMoveArrowUci}
          accentColor={bestArrowColor}
          isCapture={Boolean(displayedMove?.san.includes("x"))}
          allowDragging={
            isLiveView &&
            !showCoachOnBoard &&
            !computerBusy &&
            session.is_user_turn
          }
          onPieceDrop={handlePieceDrop}
        />

        {pendingPromo && (
          <div className={`panel ${styles.promoBar} bp-scale-in`}>
            <span className="section-label">Choose promotion piece</span>
            <div className={styles.controlsGroup}>
              {(
                [
                  ["q", "Queen"],
                  ["r", "Rook"],
                  ["b", "Bishop"],
                  ["n", "Knight"],
                ] as const
              ).map(([pieceCode, pieceName]) => (
                <button
                  key={pieceCode}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    const uci = `${pendingPromo.from}${pendingPromo.to}${pieceCode}`;
                    setPendingPromo(null);
                    void commitMoveUci(uci);
                  }}
                >
                  {pieceName}
                </button>
              ))}
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setPendingPromo(null)}
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        <div className={styles.playerStrip}>
          <div className={styles.playerIdentity}>
            <span
              className={
                bottomColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
              }
            />
            <strong>
              {bottomColor === session.user_side ? `You (${bottomColor})` : computerDisplayLabel}
            </strong>
          </div>
          {renderStripStatus(bottomColor)}
        </div>

        <div className={styles.controlsBar}>
          <div className={styles.controlsGroup}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setFlipped((f) => !f)}
            >
              <FlipIcon />
              <span>Flip</span>
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!canUndoMove}
              onClick={handleUndo}
            >
              Undo
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => handleRestart()}
            >
              Restart
            </button>
            {session.can_claim_draw && session.status !== "completed" && !computerDelaying && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleClaimDraw}
              >
                Claim draw
              </button>
            )}
          </div>

          <div className={styles.controlsGroup}>
            {(!isLiveView || showCoachOnBoard) && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  setPreviewPly(null);
                  setPreviewFen(null);
                  setShowCoachOnBoard(false);
                }}
              >
                Jump to live
              </button>
            )}
            {session.status !== "completed" && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleResign}
              >
                Resign
              </button>
            )}
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleExit}
            >
              New game
            </button>
          </div>
        </div>
      </div>

      <aside className={styles.sideColumn}>
        <div className={`panel ${styles.panelCard}`}>
          <div className={styles.sectionHeader}>
            <div>
              <span className="section-label">
                {session.opening_name} · {session.eco_range}
              </span>
              <h3>{session.variation_name}</h3>
            </div>
            {session.queue_total > 1 && (
              <span className={`mono ${styles.muted}`}>
                Line {session.queue_position}/{session.queue_total}
              </span>
            )}
          </div>

          <div className={styles.tagLine}>
            <span className={styles.dotTag}>
              <span className={`${styles.dotMarker} ${styles.dotAccent}`} />
              <span>Playing {session.user_side}</span>
            </span>
            <span className={styles.dotTag}>
              <span className={styles.dotMarker} />
              <span className="mono">{session.difficulty_label}</span>
            </span>
            <span className={styles.dotTag}>
              <span className={styles.dotMarker} />
              <span>{session.mode === "guided" ? "Guided mode" : "Challenge mode"}</span>
            </span>
          </div>

          <div className={styles.field}>
            <div className={styles.sectionHeader}>
              <span className={styles.muted}>
                Opening progress: {session.opening_ply_index}/{session.opening_total_plies} plies
              </span>
              <span className={`mono ${styles.muted} ${styles.engineStatusInline}`}>
                {isComputerThinkingNow && (
                  <span className={`bp-pulse ${styles.thinkingDot}`} aria-hidden="true" />
                )}
                <span>{engineStatusLabel}</span>
              </span>
            </div>
            <div className={styles.progressTrack} aria-hidden="true">
              <div className={styles.progressFill} style={{ width: `${progressPct}%` }} />
            </div>
          </div>

          {variations.length > 1 && (
            <div className={styles.field}>
              <label htmlFor="switch-variation" className={styles.fieldLabel}>
                Switch variation
              </label>
              <select
                id="switch-variation"
                className="select"
                value={session.variation_id}
                onChange={(e) => handleRestart(e.target.value)}
              >
                {variations.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.ply_count} plies)
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {coachNote && (
          <section
            className={`panel ${styles.coachPanel} ${coachToneClass} bp-slide-down`}
            aria-label="Practice coaching feedback"
          >
            <div className={styles.coachHeader}>
              <div className={styles.field} style={{ gap: "4px" }}>
                <div className={styles.coachMeta}>
                  <span className={`${styles.coachBadge} ${coachBadgeToneClass}`}>
                    {coachNote.classification.replace("_", " ")}
                  </span>
                  {coachNote.win_pct_loss > 0 && (
                    <span className={`mono ${styles.muted}`}>
                      -{coachNote.win_pct_loss.toFixed(1)} win%
                    </span>
                  )}
                  <span className={styles.muted}>
                    {coachNote.source === "coach"
                      ? "AI coach"
                      : coachNote.source === "book"
                        ? "Opening note"
                        : "Coach tip"}
                  </span>
                </div>
                <h4 className={styles.coachHeadline}>{coachNote.headline}</h4>
              </div>
              <div className={styles.coachHeaderActions}>
                <button
                  type="button"
                  className={styles.linkBtn}
                  onClick={() => setCoachCollapsed((c) => !c)}
                >
                  {coachCollapsed ? "Expand" : "Hide"}
                </button>
                <button
                  type="button"
                  className={styles.linkBtn}
                  aria-label="Dismiss coaching tip"
                  onClick={clearCoachNote}
                >
                  Dismiss
                </button>
              </div>
            </div>

            {!coachCollapsed && (
              <div className={styles.coachSections}>
                <div className={styles.coachItem}>
                  <span className={styles.coachItemLabel}>What happened</span>
                  <p className={styles.coachItemText}>{coachNote.what_happened}</p>
                </div>
                <div className={styles.coachItem}>
                  <span className={styles.coachItemLabel}>Why it matters</span>
                  <p className={styles.coachItemText}>{coachNote.why_mistake}</p>
                </div>
                <div className={styles.coachItem}>
                  <span className={styles.coachItemLabel}>What you missed</span>
                  <p className={styles.coachItemText}>{coachNote.what_missed}</p>
                </div>
                <div className={styles.coachItem}>
                  <span className={styles.coachItemLabel}>Better move</span>
                  <p className={styles.coachItemText}>
                    {coachNote.better_move}{" "}
                    {coachNote.pv_san.length > 0 && (
                      <span className={`mono ${styles.coachPv}`}>
                        ({coachNote.pv_san.join(" ")})
                      </span>
                    )}
                  </p>
                </div>
                <div className={`${styles.coachItem} ${styles.coachTakeaway}`}>
                  <span className={styles.coachItemLabel}>What to remember</span>
                  <p className={styles.coachItemText}>{coachNote.takeaway}</p>
                </div>

                <div className={styles.coachFooter}>
                  <div className={styles.controlsGroup}>
                    {(coachNote.best_uci || coachNote.highlight_squares.length > 0) &&
                      coachedMove && (
                        <button
                          type="button"
                          className={
                            showCoachOnBoard
                              ? "btn btn-primary btn-sm"
                              : "btn btn-secondary btn-sm"
                          }
                          onClick={() => setShowCoachOnBoard((prev) => !prev)}
                        >
                          {showCoachOnBoard ? "Back to live board" : "Show on board"}
                        </button>
                      )}
                    {coachNote.llm_available &&
                      coachNote.source !== "coach" &&
                      coachedMove && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={coachLoadingLlm}
                          onClick={() =>
                            void requestMoveCoaching(session, coachedMove, true)
                          }
                        >
                          {coachLoadingLlm && <SpinnerIcon />}
                          <span>
                            {coachLoadingLlm ? "Refining..." : "Deeper AI note"}
                          </span>
                        </button>
                      )}
                  </div>
                </div>
              </div>
            )}
          </section>
        )}

        {session.opening_completed && session.status !== "completed" && !computerDelaying && (
          <div className={`${styles.noticeBanner} bp-slide-down`}>
            <strong>Opening completed</strong> at ply {session.opening_completed_at_ply}.
            Position preserved; Stockfish ({session.difficulty_label}) is playing the full game.
          </div>
        )}

        {session.status === "deviated" && session.pending_deviation && (
          <div className={`${styles.deviationBanner} bp-slide-down`}>
            <span className="section-label">Variation deviation</span>
            <p>
              At ply {session.pending_deviation.ply}, you played{" "}
              <strong className="mono">{session.pending_deviation.played_san}</strong>, leaving{" "}
              {session.variation_name}.
            </p>
            {session.pending_deviation.expected_san ? (
              <p className={styles.muted}>
                Expected continuation:{" "}
                <strong className="mono">{session.pending_deviation.expected_san}</strong>
              </p>
            ) : (
              <div>
                <button
                  type="button"
                  className={styles.linkBtn}
                  onClick={handleRevealExpected}
                >
                  Reveal expected move
                </button>
              </div>
            )}
            <div className={styles.controlsGroup}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => handleDeviationAction("retry")}
              >
                Retry position
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleDeviationAction("continue_free_play")}
              >
                Continue free play
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleDeviationAction("restart")}
              >
                Restart variation
              </button>
            </div>
          </div>
        )}

        {engineError && (
          <div className={`${styles.errorBanner} bp-slide-down`}>
            <span>{engineError}</span>
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => void triggerEngineTurn(session)}
              >
                Retry engine move
              </button>
            </div>
          </div>
        )}

        {actionError && <div className={`${styles.errorBanner} bp-slide-down`}>{actionError}</div>}

        {session.mode === "guided" &&
          session.status === "in_opening" &&
          session.next_expected_san &&
          !computerDelaying && (
            <div className={`panel ${styles.panelCard}`}>
              <span className="section-label">Guided continuation</span>
              <p>
                Next expected move:{" "}
                <strong className="mono">{session.next_expected_san}</strong>
              </p>
              {currentOpeningNote && (
                <p className={styles.muted}>{currentOpeningNote}</p>
              )}
              {session.opening_moves.length > 0 && (
                <p className={`mono ${styles.muted}`}>
                  Full line: {session.opening_moves.join(" ")}
                </p>
              )}
            </div>
          )}

        <div className={`panel ${styles.panelCard}`}>
          <div className={styles.sectionHeader}>
            <span className="section-label">Moves</span>
            <span className={`mono ${styles.muted}`}>{effectiveMoves.length} plies</span>
          </div>
          {moveRows.length === 0 ? (
            <p className={styles.muted}>Make your opening move on the board.</p>
          ) : (
            <div className={styles.moveListScroll}>
              <table className={styles.moveTable}>
                <tbody>
                  {moveRows.map((row) => (
                    <tr key={row.moveNum}>
                      <td className={`mono ${styles.moveNumCell}`}>{row.moveNum}.</td>
                      {[row.white, row.black].map((mv, idx) => {
                        if (!mv) return <td key={idx} className={styles.moveCell} />;
                        const active =
                          (previewPly !== null && previewPly === mv.ply) ||
                          (previewPly === null &&
                            previewFen === null &&
                            mv.ply === effectiveMoves.length);
                        return (
                          <td key={mv.ply} className={styles.moveCell}>
                            <button
                              ref={active ? activeMoveBtnRef : null}
                              type="button"
                              className={
                                active
                                  ? `${styles.moveBtn} ${styles.moveBtnSelected}`
                                  : styles.moveBtn
                              }
                              onClick={() => {
                                setShowCoachOnBoard(false);
                                setPreviewFen(null);
                                setPreviewPly(
                                  mv.ply === effectiveMoves.length ? null : mv.ply
                                );
                              }}
                            >
                              <span className="mono">{mv.san}</span>
                              <span className={styles.muted}>
                                {mv.source === "opening_forced"
                                  ? "book"
                                  : mv.source === "user_deviation"
                                    ? "dev"
                                    : mv.source === "engine"
                                      ? "eng"
                                      : ""}
                              </span>
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {session.status === "completed" && session.report && (
          <div className={`panel ${styles.panelCard} bp-slide-up`}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Post-game report</span>
                <h3>
                  Result: {(session.report.result || "done").toUpperCase()} (
                  {session.report.termination || "complete"})
                </h3>
              </div>
              {session.has_next_in_queue && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={handleNextVariation}
                >
                  Next variation
                </button>
              )}
            </div>

            <div className={styles.reportMetrics}>
              <div>
                <span className="section-label">Opening completed</span>
                <div className={styles.metricValue}>
                  {session.report.opening_completed ? "Yes" : "No"}
                </div>
              </div>
              <div>
                <span className="section-label">Correct moves</span>
                <div className={styles.metricValue}>
                  <CountUpValue value={session.report.correct_opening_moves} />
                </div>
              </div>
              <div>
                <span className="section-label">Deviations</span>
                <div className={styles.metricValue}>
                  <CountUpValue value={session.report.deviation_count} />
                </div>
              </div>
            </div>

            {session.report.analysis_available ? (
              session.report.inaccurate_opening_moves.length > 0 ? (
                <div className={styles.field}>
                  <span className="section-label">Opening inaccuracies</span>
                  <ul className={styles.plainList}>
                    {session.report.inaccurate_opening_moves.map((m) => (
                      <li key={m.ply}>
                        Ply {m.ply}: <strong className="mono">{m.san}</strong> ({m.classification}
                        , -{m.win_pct_loss.toFixed(1)} win%
                        {m.best_san ? `, best: ${m.best_san}` : ""})
                      </li>
                    ))}
                  </ul>
                </div>
              ) : (
                <p className={styles.muted}>
                  No inaccuracies or blunders detected during the opening phase.
                </p>
              )
            ) : (
              <p className={styles.muted}>
                Engine analysis unavailable; opening move inaccuracies omitted rather than estimated.
              </p>
            )}

            {session.report.key_positions.length > 0 && (
              <div className={styles.field}>
                <span className="section-label">Key positions</span>
                <ul className={styles.plainList}>
                  {session.report.key_positions.map((kp, i) => (
                    <li key={i}>
                      <button
                        type="button"
                        className={styles.linkBtn}
                        onClick={() => {
                          setShowCoachOnBoard(false);
                          setPreviewPly(null);
                          setPreviewFen(kp.fen);
                        }}
                      >
                        Ply {kp.ply} ({kp.label})
                      </button>{" "}
                      — {kp.note}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {session.report.areas_for_improvement.length > 0 && (
              <div className={styles.field}>
                <span className="section-label">Areas for improvement</span>
                <ul className={styles.plainList}>
                  {session.report.areas_for_improvement.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
