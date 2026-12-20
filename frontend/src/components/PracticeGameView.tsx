import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { ENGINE_MODE, evaluatePositionUnified } from "../engine";
import {
  api,
  ApiError,
  type PracticeDifficulty,
  type PracticeMoveRecord,
  type PracticeSession,
  type PracticeVariation,
} from "../lib/api";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import { useReducedMotion } from "../lib/motion";
import { scrollRowWithin } from "../lib/scroll";
import { isEditableTarget } from "../lib/scroll";
import {
  consumeFocusHintShouldShow,
  readStoredFocusMode,
  toggleDocumentFullscreen,
  writeStoredFocusMode,
} from "../lib/focusMode";
import styles from "../pages/PracticePage.module.css";
import { ChessBoardView } from "./ChessBoardView";
import { FocusShell } from "./FocusShell";
import { FlipIcon } from "./Icons";
import { CountUpValue } from "./MotionPrimitives";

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
  const [engineError, setEngineError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const engineAbortRef = useRef<AbortController | null>(null);
  const difficultiesRef = useRef<PracticeDifficulty[]>(difficulties);
  const activeMoveBtnRef = useRef<HTMLButtonElement | null>(null);
  const moveListScrollRef = useRef<HTMLDivElement | null>(null);
  const focusContainerRef = useRef<HTMLDivElement | null>(null);
  const [focusMode, setFocusMode] = useState<boolean>(() => readStoredFocusMode());
  const [showEscHint, setShowEscHint] = useState(false);

  useEffect(() => {
    difficultiesRef.current = difficulties;
  }, [difficulties]);

  useEffect(() => {
    scrollRowWithin(moveListScrollRef.current, activeMoveBtnRef.current);
  }, [session.moves.length, previewPly, reducedMotion, focusMode]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (isEditableTarget(event.target)) return;
      if (event.key === "z" || event.key === "Z") {
        event.preventDefault();
        setFocusMode((prev) => {
          const next = !prev;
          writeStoredFocusMode(next);
          if (next) setShowEscHint(consumeFocusHintShouldShow());
          return next;
        });
      } else if (event.key === "Escape") {
        if (document.fullscreenElement) {
          event.preventDefault();
          void document.exitFullscreen?.().catch(() => {});
        } else if (focusMode) {
          event.preventDefault();
          setFocusMode(false);
          writeStoredFocusMode(false);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focusMode]);

  useEffect(() => {
    setSession(initialSession);
    setFlipped(false);
    setPreviewPly(null);
    setPreviewFen(null);
    setPendingPromo(null);
    setEngineError(null);
    setActionError(null);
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
      setSession(next);
      setPreviewPly(null);
      setPreviewFen(null);
      onSessionChange(next);
    },
    [onSessionChange]
  );

  const triggerEngineTurn = useCallback(
    async (targetSession: PracticeSession) => {
      if (!targetSession.engine_turn_pending || targetSession.status !== "free_play") {
        return;
      }
      engineAbortRef.current?.abort();
      const ctrl = new AbortController();
      engineAbortRef.current = ctrl;

      setEngineThinking(true);
      setEngineError(null);

      try {
        let browserMoveUci: string | undefined;
        if (ENGINE_MODE === "browser") {
          const profile = difficultiesRef.current.find((d) => d.id === targetSession.difficulty);
          const evalRes = await evaluatePositionUnified(
            targetSession.current_fen,
            profile?.depth ?? 8,
            1,
            ctrl.signal
          );
          browserMoveUci = evalRes.lines[0]?.move_uci;
          if (!browserMoveUci) {
            throw new Error("Browser Stockfish returned no move.");
          }
        }
        const updated = await api.requestPracticeEngineMove(
          targetSession.id,
          targetSession.state_version,
          browserMoveUci,
          ctrl.signal
        );
        if (!ctrl.signal.aborted) {
          updateSession(updated);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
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
    if (session.engine_turn_pending && session.status === "free_play") {
      void triggerEngineTurn(session);
    }
    return () => {
      engineAbortRef.current?.abort();
    };
  }, [session.id, session.state_version, session.engine_turn_pending, session.status, triggerEngineTurn]);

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

  async function commitMoveUci(moveUci: string) {
    setSubmittingMove(true);
    setActionError(null);
    setEngineError(null);
    try {
      const updated = await api.submitPracticeMove(
        session.id,
        moveUci,
        session.state_version
      );
      updateSession(updated);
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
      submittingMove ||
      engineThinking ||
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
    engineAbortRef.current?.abort();
    setActionError(null);
    try {
      const updated = await api.resolvePracticeDeviation(
        session.id,
        action,
        session.state_version
      );
      updateSession(updated);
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
    engineAbortRef.current?.abort();
    setEngineThinking(false);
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
    engineAbortRef.current?.abort();
    setEngineThinking(false);
    setEngineError(null);
    setActionError(null);
    try {
      const updated = await api.restartPracticeSession(session.id, variationId);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to restart session.");
    }
  }

  async function handleResign() {
    engineAbortRef.current?.abort();
    setActionError(null);
    try {
      const updated = await api.resignPracticeSession(session.id);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to resign.");
    }
  }

  async function handleClaimDraw() {
    engineAbortRef.current?.abort();
    setActionError(null);
    try {
      const updated = await api.claimDrawPracticeSession(session.id);
      updateSession(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Draw not available.");
    }
  }

  async function handleNextVariation() {
    try {
      const nextSess = await api.nextPracticeVariation(session.id);
      updateSession(nextSess);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed loading next variation."
      );
    }
  }

  const displayedMove =
    previewPly !== null
      ? session.moves.find((m) => m.ply === previewPly) ?? null
      : session.moves[session.moves.length - 1] ?? null;

  const displayFen = previewFen
    ? previewFen
    : previewPly !== null
      ? displayedMove?.fen_after ?? session.current_fen
      : session.current_fen;

  const lastMoveUci = previewFen
    ? null
    : displayedMove?.uci ?? null;

  const moveRows: Array<{ moveNum: number; white?: PracticeMoveRecord; black?: PracticeMoveRecord }> = [];
  for (let i = 0; i < session.moves.length; i += 2) {
    moveRows.push({
      moveNum: i / 2 + 1,
      white: session.moves[i],
      black: session.moves[i + 1],
    });
  }

  const progressPct =
    session.opening_total_plies > 0
      ? Math.min(100, Math.round((session.opening_ply_index / session.opening_total_plies) * 100))
      : 100;

  const engineStatusLabel =
    session.status === "completed"
      ? `Game ended (${session.termination || "complete"})`
      : engineError
        ? "Engine unavailable"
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

  const currentOpeningNote =
    session.mode === "guided" && session.opening_ply_index < session.opening_total_plies
      ? session.opening_notes.find((n) => n.ply === session.opening_ply_index + 1)?.text
      : null;

  const minUndoPlies =
    session.user_side === "black" && session.opening_total_plies > 0 ? 1 : 0;
  const canUndoMove =
    session.status !== "completed" &&
    (session.status === "deviated" || session.moves.length > minUndoPlies);

  return focusMode ? (
    <FocusShell
      containerRef={focusContainerRef}
      ariaLabel="Practice Focus mode"
      noEvalBar
      showEscHint={showEscHint}
      headerLeft={
        <>
          <span>{session.opening_name}</span>
          <span className="mono">· {session.eco_range}</span>
          <span>· {session.variation_name}</span>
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
            onClick={() => {
              setFocusMode(false);
              writeStoredFocusMode(false);
            }}
          >
            Exit
          </button>
        </>
      }
      boardTop={
        <div className={styles.playerStrip}>
          <div className={styles.playerIdentity}>
            <span
              className={
                topColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
              }
            />
            <strong>
              {topColor === session.user_side
                ? `You (${topColor})`
                : `Computer · ${session.difficulty_label}`}
            </strong>
          </div>
          {session.side_to_move === topColor && session.status !== "completed" && (
            <span className={`mono ${styles.turnStatus}`}>To move</span>
          )}
        </div>
      }
      board={
        <div style={{ width: "100%", height: "100%" }}>
          <ChessBoardView
            id={`practice-focus-board-${session.id}`}
            fen={displayFen}
            orientation={orientation}
            lastMoveUci={lastMoveUci}
            bestMoveArrowUci={null}
            accentColor={bestArrowColor}
            isCapture={Boolean(displayedMove?.san.includes("x"))}
            allowDragging={
              isLiveView && !submittingMove && !engineThinking && session.is_user_turn
            }
            onPieceDrop={handlePieceDrop}
          />
        </div>
      }
      boardBottom={
        <div className={styles.playerStrip}>
          <div className={styles.playerIdentity}>
            <span
              className={
                bottomColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
              }
            />
            <strong>
              {bottomColor === session.user_side
                ? `You (${bottomColor})`
                : `Computer · ${session.difficulty_label}`}
            </strong>
          </div>
          {session.side_to_move === bottomColor && session.status !== "completed" && (
            <span className={`mono ${styles.turnStatus}`}>To move</span>
          )}
        </div>
      }
      controls={
        <>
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
          </div>
          <div className={styles.controlsGroup}>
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
              onClick={() => {
                setFocusMode(false);
                writeStoredFocusMode(false);
              }}
            >
              Exit Focus
            </button>
          </div>
        </>
      }
      sideTop={
        <div style={{ padding: "12px 14px", display: "flex", flexDirection: "column", gap: "6px" }}>
          <span className="section-label">
            Opening progress: {session.opening_ply_index}/{session.opening_total_plies} plies
          </span>
          <span className={`mono ${styles.muted}`}>{engineStatusLabel}</span>
          {session.mode === "guided" && session.next_expected_san && (
            <span className="mono">Next: {session.next_expected_san}</span>
          )}
        </div>
      }
      sideMiddle={
        <div
          ref={moveListScrollRef}
          style={{ padding: "8px 12px", overflowY: "auto", flex: 1, minHeight: 0 }}
        >
          {moveRows.length === 0 ? (
            <p className={styles.muted}>Make your opening move on the board.</p>
          ) : (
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
                          mv.ply === session.moves.length);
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
                              setPreviewFen(null);
                              setPreviewPly(
                                mv.ply === session.moves.length ? null : mv.ply
                              );
                            }}
                          >
                            <span className="mono">{mv.san}</span>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      }
    />
  ) : (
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
              {topColor === session.user_side
                ? `You (${topColor})`
                : `Computer · ${session.difficulty_label}`}
            </strong>
          </div>
          {session.side_to_move === topColor && session.status !== "completed" && (
            <span className={`mono ${styles.turnStatus} bp-fade-in`}>To move</span>
          )}
        </div>

        <ChessBoardView
          id={`practice-board-${session.id}`}
          fen={displayFen}
          orientation={orientation}
          lastMoveUci={lastMoveUci}
          bestMoveArrowUci={null}
          accentColor={bestArrowColor}
          isCapture={Boolean(displayedMove?.san.includes("x"))}
          allowDragging={
            isLiveView &&
            !submittingMove &&
            !engineThinking &&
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
              {bottomColor === session.user_side
                ? `You (${bottomColor})`
                : `Computer · ${session.difficulty_label}`}
            </strong>
          </div>
          {session.side_to_move === bottomColor && session.status !== "completed" && (
            <span className={`mono ${styles.turnStatus}`}>To move</span>
          )}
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
            {session.can_claim_draw && session.status !== "completed" && (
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
            {!isLiveView && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  setPreviewPly(null);
                  setPreviewFen(null);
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
              onClick={() => {
                setFocusMode(true);
                writeStoredFocusMode(true);
                setShowEscHint(consumeFocusHintShouldShow());
              }}
              title="Focus mode (Z)"
            >
              Focus
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onExitToHub}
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
                Opening · <span className="mono">{session.eco_range}</span>
              </span>
              <h2 className={styles.openingHeading}>{session.opening_name}</h2>
              <h3 className={styles.variationHeading}>{session.variation_name}</h3>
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
              <span>{session.difficulty_label}</span>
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
                {engineThinking && !engineError && session.status !== "completed" && (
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

        {session.opening_completed && session.status !== "completed" && (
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
          session.next_expected_san && (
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
            <span className={`mono ${styles.muted}`}>{session.moves.length} plies</span>
          </div>
          {moveRows.length === 0 ? (
            <p className={styles.muted}>Make your opening move on the board.</p>
          ) : (
            <div ref={moveListScrollRef} className={styles.moveListScroll}>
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
                            mv.ply === session.moves.length);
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
                                setPreviewFen(null);
                                setPreviewPly(
                                  mv.ply === session.moves.length ? null : mv.ply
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
                <h2 className={styles.reportHeading}>
                  Result: {(session.report.result || "done").toUpperCase()} (
                  {session.report.termination || "complete"})
                </h2>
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
