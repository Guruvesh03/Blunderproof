import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ChessBoardView } from "../components/ChessBoardView";
import { EvalBar } from "../components/EvalBar";
import { EvalGraph } from "../components/EvalGraph";
import {
  FlipIcon,
  StepFirstIcon,
  StepLastIcon,
  StepNextIcon,
  StepPrevIcon,
} from "../components/Icons";
import { api, ApiError, type AnalysisJob, type GameDetail, type MoveRecord } from "../lib/api";
import {
  buildFallbackSentence,
  classificationColorVar,
  classificationMarker,
  formatClockMs,
  formatEvalWhite,
  isInaccuracyOrWorse,
  parseTopEvalLines,
  uciLineToSan,
  whiteWinPctAfterMove,
} from "../lib/chessFormat";
import type { ThemeMode } from "../lib/theme";
import styles from "./ReviewPage.module.css";

const STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

interface ReviewPageProps {
  theme: ThemeMode;
}

interface PlayerInfo {
  name: string;
  rating: number | null;
}

function parsePgnTag(pgn: string, tag: string): string | null {
  const regex = new RegExp(`^\\[${tag}\\s+"([^"]*)"\\]`, "m");
  const match = pgn.match(regex);
  return match ? match[1].trim() : null;
}

function parseIntTag(pgn: string, tag: string): number | null {
  const val = parsePgnTag(pgn, tag);
  if (!val || !/^\d+$/.test(val)) return null;
  return Number(val);
}

function resolvePlayers(game: GameDetail): { white: PlayerInfo; black: PlayerInfo } {
  const pgnWhite = parsePgnTag(game.pgn, "White");
  const pgnBlack = parsePgnTag(game.pgn, "Black");
  const pgnWhiteElo = parseIntTag(game.pgn, "WhiteElo");
  const pgnBlackElo = parseIntTag(game.pgn, "BlackElo");

  if (game.my_color === "white") {
    return {
      white: {
        name: game.my_username || pgnWhite || "White",
        rating: game.my_rating ?? pgnWhiteElo,
      },
      black: {
        name: game.opponent_username || pgnBlack || "Black",
        rating: game.opponent_rating ?? pgnBlackElo,
      },
    };
  }
  if (game.my_color === "black") {
    return {
      white: {
        name: game.opponent_username || pgnWhite || "White",
        rating: game.opponent_rating ?? pgnWhiteElo,
      },
      black: {
        name: game.my_username || pgnBlack || "Black",
        rating: game.my_rating ?? pgnBlackElo,
      },
    };
  }

  return {
    white: { name: pgnWhite || "White", rating: pgnWhiteElo },
    black: { name: pgnBlack || "Black", rating: pgnBlackElo },
  };
}

function clockAtPly(
  moves: MoveRecord[],
  ply: number,
  color: "white" | "black",
  baseSeconds: number | null
): number | null {
  for (let i = Math.min(ply, moves.length) - 1; i >= 0; i -= 1) {
    if (moves[i].color === color && moves[i].clock_remaining_ms !== null) {
      return moves[i].clock_remaining_ms;
    }
  }
  return baseSeconds !== null ? baseSeconds * 1000 : null;
}

export function ReviewPage({ theme }: ReviewPageProps) {
  const { id } = useParams<{ id: string }>();
  const gameId = Number(id);

  const [game, setGame] = useState<GameDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPly, setSelectedPly] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [orientationInit, setOrientationInit] = useState(false);
  const [activeJob, setActiveJob] = useState<AnalysisJob | null>(null);
  const [queuing, setQueuing] = useState(false);

  const selectedCellRef = useRef<HTMLButtonElement | null>(null);

  const loadGame = useCallback(async () => {
    if (!Number.isFinite(gameId) || gameId <= 0) {
      setError("Invalid game ID.");
      setLoading(false);
      return;
    }
    try {
      const detail = await api.getGame(gameId);
      setGame(detail);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load game.");
    } finally {
      setLoading(false);
    }
  }, [gameId]);

  useEffect(() => {
    setOrientationInit(false);
    setSelectedPly(0);
    setLoading(true);
    void loadGame();
  }, [loadGame]);

  useEffect(() => {
    if (game && !orientationInit) {
      setFlipped(game.my_color === "black");
      setOrientationInit(true);
    }
  }, [game, orientationInit]);

  // Poll jobs while game is queued/running
  useEffect(() => {
    if (!game) return;
    if (game.analysis_status !== "queued" && game.analysis_status !== "running") {
      setActiveJob(null);
      return;
    }

    let cancelled = false;
    const poll = async () => {
      try {
        const jobs = await api.getJobs();
        if (cancelled) return;
        const latest = jobs.find((j) => j.game_id === game.id) ?? null;
        setActiveJob(latest);
        if (!latest || latest.status === "done" || latest.status === "failed") {
          await loadGame();
        }
      } catch {
        // Ignore transient poll error.
      }
    };

    void poll();
    const timer = window.setInterval(() => {
      void poll();
    }, 1500);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [game?.id, game?.analysis_status, loadGame]);

  const moves = useMemo(
    () => (game ? [...game.moves].sort((a, b) => a.ply - b.ply) : []),
    [game]
  );

  // Keyboard navigation
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      if (event.key === "ArrowLeft") {
        event.preventDefault();
        setSelectedPly((p) => Math.max(0, p - 1));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        setSelectedPly((p) => Math.min(moves.length, p + 1));
      } else if (event.key === "Home") {
        event.preventDefault();
        setSelectedPly(0);
      } else if (event.key === "End") {
        event.preventDefault();
        setSelectedPly(moves.length);
      } else if (event.key === "f" || event.key === "F") {
        event.preventDefault();
        setFlipped((prev) => !prev);
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [moves.length]);

  useEffect(() => {
    selectedCellRef.current?.scrollIntoView({ block: "nearest" });
  }, [selectedPly]);

  async function handleAnalyzeGame() {
    if (!game) return;
    setQueuing(true);
    setError(null);
    try {
      const job = await api.analyzeGame(game.id);
      setActiveJob(job);
      await loadGame();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to queue analysis.");
    } finally {
      setQueuing(false);
    }
  }

  if (loading) {
    return <p className={styles.muted}>Loading game.</p>;
  }

  if (error || !game) {
    return (
      <section className={styles.errorWrap}>
        <Link to="/games" className="btn btn-secondary btn-sm">
          Back to Games
        </Link>
        <p className={styles.errorText}>{error || "Game not found."}</p>
      </section>
    );
  }

  const orientation: "white" | "black" = flipped ? "black" : "white";
  const selectedMove: MoveRecord | null =
    selectedPly > 0 ? (moves[selectedPly - 1] ?? null) : null;
  const currentFen = selectedMove ? selectedMove.fen_after : STARTING_FEN;
  const lastMoveUci = selectedMove ? selectedMove.uci : null;

  const showBestArrow = Boolean(
    selectedMove &&
      isInaccuracyOrWorse(selectedMove.classification) &&
      selectedMove.best_uci
  );
  const bestMoveArrowUci = showBestArrow && selectedMove ? selectedMove.best_uci : null;
  const accentHex = theme === "paper" ? "#8A6A24" : "#C9A55C";

  const players = resolvePlayers(game);
  const topColor: "white" | "black" = orientation === "white" ? "black" : "white";
  const bottomColor: "white" | "black" = orientation === "white" ? "white" : "black";
  const topPlayer = players[topColor];
  const bottomPlayer = players[bottomColor];
  const topClock = clockAtPly(moves, selectedPly, topColor, game.base_seconds);
  const bottomClock = clockAtPly(moves, selectedPly, bottomColor, game.base_seconds);

  const whiteWinPct = selectedMove ? whiteWinPctAfterMove(selectedMove) : 50;
  const evalLabel = selectedMove
    ? formatEvalWhite(selectedMove.eval_after_cp, selectedMove.mate_after)
    : "0.00";

  // Pair moves into fullmove rows
  const moveRows: Array<{ moveNum: number; white?: MoveRecord; black?: MoveRecord }> = [];
  for (let i = 0; i < moves.length; i += 2) {
    moveRows.push({
      moveNum: Math.floor(i / 2) + 1,
      white: moves[i],
      black: moves[i + 1],
    });
  }

  const isAnalyzed = game.analysis_status === "done";
  const isBusy = game.analysis_status === "queued" || game.analysis_status === "running";

  const topLines = selectedMove ? parseTopEvalLines(selectedMove.best_line_json) : [];
  const pvSan =
    selectedMove && topLines[0]?.pv?.length
      ? uciLineToSan(selectedMove.fen_before, topLines[0].pv, 5)
      : "";

  const moveTitle = selectedMove
    ? `${Math.ceil(selectedMove.ply / 2)}${selectedMove.color === "white" ? "." : "..."} ${selectedMove.san}`
    : "Starting position";

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.headerLeft}>
          <Link to="/games" className={styles.backLink}>
            ← Games
          </Link>
          <div className={styles.titleBlock}>
            <h1>{game.opening_name || "Game Review"}</h1>
            <div className={styles.metaLine}>
              {game.eco && <span className={`mono ${styles.metaChip}`}>{game.eco}</span>}
              {game.time_control && (
                <span className={`mono ${styles.metaChip}`}>{game.time_control}</span>
              )}
              {game.accuracy_me !== null && (
                <span className={`mono ${styles.metaChip}`}>
                  Accuracy {game.accuracy_me.toFixed(1)}%
                </span>
              )}
              {game.termination && <span className={styles.metaChip}>{game.termination}</span>}
            </div>
          </div>
        </div>

        <div className={styles.headerActions}>
          {!isAnalyzed && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={queuing || isBusy}
              onClick={handleAnalyzeGame}
            >
              {isBusy
                ? `Analyzing ${Math.round((activeJob?.progress ?? 0) * 100)}%`
                : queuing
                  ? "Queuing..."
                  : "Analyze this game"}
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setFlipped((f) => !f)}
            title="Flip board (F)"
          >
            <FlipIcon />
            <span>Flip</span>
          </button>
        </div>
      </header>

      <div className={styles.workspace}>
        <div className={styles.boardColumn}>
          <div className={styles.playerStrip}>
            <div className={styles.playerIdentity}>
              <span
                className={
                  topColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
                }
              />
              <span className={styles.playerName}>{topPlayer.name}</span>
              {topPlayer.rating !== null && (
                <span className={`mono ${styles.playerRating}`}>{topPlayer.rating}</span>
              )}
            </div>
            <span className={`mono ${styles.clock}`}>{formatClockMs(topClock)}</span>
          </div>

          <div className={styles.boardRow}>
            <EvalBar
              whiteWinPct={whiteWinPct}
              evalLabel={evalLabel}
              orientation={orientation}
            />
            <div className={styles.boardFrame}>
              <ChessBoardView
                fen={currentFen}
                orientation={orientation}
                lastMoveUci={lastMoveUci}
                bestMoveArrowUci={bestMoveArrowUci}
                accentColor={accentHex}
              />
            </div>
          </div>

          <div className={styles.playerStrip}>
            <div className={styles.playerIdentity}>
              <span
                className={
                  bottomColor === "white" ? styles.colorSquareWhite : styles.colorSquareBlack
                }
              />
              <span className={styles.playerName}>{bottomPlayer.name}</span>
              {bottomPlayer.rating !== null && (
                <span className={`mono ${styles.playerRating}`}>{bottomPlayer.rating}</span>
              )}
            </div>
            <span className={`mono ${styles.clock}`}>{formatClockMs(bottomClock)}</span>
          </div>

          <div className={styles.controls}>
            <div className={styles.transportGroup}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly(0)}
                disabled={selectedPly === 0}
                aria-label="First position (Home)"
              >
                <StepFirstIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly((p) => Math.max(0, p - 1))}
                disabled={selectedPly === 0}
                aria-label="Previous move (Left arrow)"
              >
                <StepPrevIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly((p) => Math.min(moves.length, p + 1))}
                disabled={selectedPly >= moves.length}
                aria-label="Next move (Right arrow)"
              >
                <StepNextIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly(moves.length)}
                disabled={selectedPly >= moves.length}
                aria-label="Final position (End)"
              >
                <StepLastIcon />
              </button>
            </div>
            <span className={`mono ${styles.plyCounter}`}>
              Ply {selectedPly} / {moves.length}
            </span>
          </div>

          <EvalGraph
            moves={moves}
            myColor={game.my_color}
            selectedPly={selectedPly}
            onSelectPly={setSelectedPly}
          />
        </div>

        <aside className={styles.sideColumn}>
          <div className={`panel ${styles.moveListPanel}`}>
            <div className={styles.panelHeader}>
              <span className="section-label">Moves</span>
              <span className={`mono ${styles.muted}`}>{moves.length} plies</span>
            </div>
            <div className={styles.moveListScroll}>
              <table className={styles.moveTable}>
                <tbody>
                  {moveRows.map((row) => (
                    <tr key={row.moveNum}>
                      <td className={`mono ${styles.moveNumCell}`}>{row.moveNum}.</td>
                      {[row.white, row.black].map((mv, idx) => {
                        if (!mv) {
                          return <td key={idx} className={styles.moveCell} />;
                        }
                        const isSelected = mv.ply === selectedPly;
                        const marker = classificationMarker(mv.classification);
                        const showQuietMarker =
                          marker === "?!" || marker === "?" || marker === "??";
                        const isBook = marker === "book";

                        return (
                          <td key={mv.ply} className={styles.moveCell}>
                            <button
                              ref={isSelected ? selectedCellRef : null}
                              type="button"
                              className={
                                isSelected
                                  ? `${styles.moveBtn} ${styles.moveBtnSelected}`
                                  : styles.moveBtn
                              }
                              onClick={() => setSelectedPly(mv.ply)}
                            >
                              <span className={styles.sanText}>{mv.san}</span>
                              {showQuietMarker && (
                                <span
                                  className={`mono ${styles.moveMarker}`}
                                  style={{ color: classificationColorVar(mv.classification) }}
                                >
                                  {marker}
                                </span>
                              )}
                              {isBook && <span className={styles.bookMarker}>book</span>}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={`panel ${styles.explainPanel}`}>
            <div className={styles.explainTop}>
              <h2 className={styles.moveHeading}>{moveTitle}</h2>
              <div className={styles.tagRow}>
                {selectedMove?.classification && (
                  <span className={styles.clsTag}>
                    <span
                      className={styles.clsDot}
                      style={{
                        backgroundColor: classificationColorVar(selectedMove.classification),
                      }}
                    />
                    <span>{selectedMove.classification}</span>
                  </span>
                )}
                {selectedMove?.missed_win && (
                  <span className={styles.clsTag}>
                    <span
                      className={styles.clsDot}
                      style={{ backgroundColor: "var(--cls-missed-win)" }}
                    />
                    <span>missed win</span>
                  </span>
                )}
              </div>
            </div>

            {!isAnalyzed ? (
              <div className={styles.unanalyzedBox}>
                <p className={styles.explainBody}>
                  This game has not been analyzed by Stockfish yet. Run analysis to populate
                  move evaluations, classifications, and best lines.
                </p>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={queuing || isBusy}
                  onClick={handleAnalyzeGame}
                >
                  {isBusy
                    ? `Analyzing (${Math.round((activeJob?.progress ?? 0) * 100)}%)...`
                    : queuing
                      ? "Queuing..."
                      : "Analyze this game"}
                </button>
              </div>
            ) : !selectedMove ? (
              <p className={styles.explainBody}>
                Select a move from the table or step forward with the arrow keys to inspect
                evaluations and engine alternatives.
              </p>
            ) : (
              <div className={styles.explainDetails}>
                <div className={styles.evalDiffRow}>
                  <span className="section-label">Evaluation</span>
                  <span className="mono">
                    {formatEvalWhite(selectedMove.eval_before_cp, selectedMove.mate_before)}
                    {" → "}
                    {formatEvalWhite(selectedMove.eval_after_cp, selectedMove.mate_after)}
                  </span>
                  {selectedMove.time_spent_ms !== null && (
                    <span className={`mono ${styles.muted}`}>
                      {(selectedMove.time_spent_ms / 1000).toFixed(1)}s spent
                    </span>
                  )}
                </div>

                {selectedMove.best_san && (
                  <div className={styles.enginePref}>
                    <span className={styles.prefLabel}>
                      Engine prefers:{" "}
                      <strong className={styles.prefSan}>{selectedMove.best_san}</strong>
                    </span>
                    {pvSan && <p className={`mono ${styles.pvLine}`}>{pvSan}</p>}
                  </div>
                )}

                <p className={styles.explainBody}>{buildFallbackSentence(selectedMove)}</p>
              </div>
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}
