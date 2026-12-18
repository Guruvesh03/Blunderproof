import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ChessBoardView } from "../components/ChessBoardView";
import { ClockGraph } from "../components/ClockGraph";
import { EvalBar } from "../components/EvalBar";
import { EvalGraph } from "../components/EvalGraph";
import { SkeletonWorkspace, SpinnerIcon } from "../components/MotionPrimitives";
import { useReducedMotion } from "../lib/motion";
import { analyzeGameInBrowser, ENGINE_MODE, evaluatePositionUnified } from "../engine";
import {
  FlipIcon,
  StepFirstIcon,
  StepLastIcon,
  StepNextIcon,
  StepPrevIcon,
} from "../components/Icons";
import {
  api,
  ApiError,
  type AnalysisJob,
  type AskResponse,
  type EvalResponse,
  type ExplainMoveResponse,
  type GameDetail,
  type LlmUsageResponse,
  type MoveRecord,
} from "../lib/api";
import {
  buildFallbackSentence,
  classificationColorVar,
  classificationMarker,
  classificationTextColorVar,
  formatClockMs,
  formatEvalWhite,
  isInaccuracyOrWorse,
  parseTopEvalLines,
  uciLineToSan,
  whiteWinPctAfterMove,
} from "../lib/chessFormat";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import styles from "./ReviewPage.module.css";

const STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

interface ReviewPageProps {
  theme: ThemeMode;
}

interface PlayerInfo {
  name: string;
  rating: number | null;
}

interface ParsedFacts {
  time_pressure?: boolean;
  tactic_subtype?: string | null;
}

function parseFacts(factsJson: string | null): ParsedFacts {
  if (!factsJson) return {};
  try {
    return JSON.parse(factsJson) as ParsedFacts;
  } catch {
    return {};
  }
}

function formatBlunderCategoryLabel(category: string, tacticSubtype?: string | null): string {
  const base = category.replace(/_/g, " ");
  if (category === "walked_into_tactic" && tacticSubtype) {
    return `${base} · ${tacticSubtype.replace(/_/g, " ")}`;
  }
  return base;
}

function cpToWhiteWinPct(cp: number | null, mate: number | null, fen: string): number {
  if (mate !== null) {
    if (mate === 0) {
      const turn = fen.split(" ")[1];
      return turn === "b" ? 100 : 0;
    }
    return mate > 0 ? 100 : 0;
  }
  if (cp === null) return 50;
  const exp = Math.exp(Math.max(-60, Math.min(60, -0.00368208 * cp)));
  return 50 + 50 * (2 / (1 + exp) - 1);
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
  const reducedMotion = useReducedMotion();
  const { id } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const gameId = Number(id);
  const requestedPlyRaw = searchParams.get("ply");

  const [game, setGame] = useState<GameDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPly, setSelectedPly] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [orientationInit, setOrientationInit] = useState(false);
  const [activeJob, setActiveJob] = useState<AnalysisJob | null>(null);
  const [queuing, setQueuing] = useState(false);
  const [browserProgress, setBrowserProgress] = useState<number | null>(null);

  // Explore ("what-if") state
  const [exploreMode, setExploreMode] = useState(false);
  const [exploreFen, setExploreFen] = useState(STARTING_FEN);
  const [exploreLastMoveUci, setExploreLastMoveUci] = useState<string | null>(null);
  const [exploreMovesSan, setExploreMovesSan] = useState<string[]>([]);
  const [exploreEval, setExploreEval] = useState<EvalResponse | null>(null);
  const [exploreLoading, setExploreLoading] = useState(false);
  const [exploreError, setExploreError] = useState<string | null>(null);

  // Find the move ("hidden answer") state on mistakes
  const [findMoveMode, setFindMoveMode] = useState(false);
  const [revealedPlies, setRevealedPlies] = useState<Record<number, boolean>>({});
  const [findAttemptNote, setFindAttemptNote] = useState<Record<number, string>>({});

  // LLM coach notes & Ask state
  const [llmUsage, setLlmUsage] = useState<LlmUsageResponse | null>(null);
  const [coachOverrides, setCoachOverrides] = useState<Record<number, ExplainMoveResponse>>({});
  const [explainingDeep, setExplainingDeep] = useState(false);
  const [askQuestion, setAskQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askAnswer, setAskAnswer] = useState<AskResponse | null>(null);
  const [askError, setAskError] = useState<string | null>(null);

  const selectedCellRef = useRef<HTMLButtonElement | null>(null);
  const plyInitKeyRef = useRef<string | null>(null);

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
    if (!game || game.id !== gameId) return;
    const key = `${gameId}:${requestedPlyRaw ?? ""}`;
    if (plyInitKeyRef.current === key) return;
    plyInitKeyRef.current = key;
    if (requestedPlyRaw !== null && requestedPlyRaw !== "") {
      const parsed = Number(requestedPlyRaw);
      if (Number.isInteger(parsed)) {
        const clamped = Math.max(0, Math.min(game.moves.length, parsed));
        setSelectedPly(clamped);
        return;
      }
    }
    setSelectedPly(0);
  }, [game, gameId, requestedPlyRaw]);

  useEffect(() => {
    setOrientationInit(false);
    plyInitKeyRef.current = null;
    setSelectedPly(0);
    setExploreMode(false);
    setFindMoveMode(false);
    setRevealedPlies({});
    setFindAttemptNote({});
    setCoachOverrides({});
    setAskAnswer(null);
    setAskError(null);
    setLoading(true);
    void loadGame();
    api.getLlmUsage().then(setLlmUsage).catch(() => {});
  }, [loadGame]);

  useEffect(() => {
    if (game && !orientationInit) {
      setFlipped(game.my_color === "black");
      setOrientationInit(true);
    }
  }, [game, orientationInit]);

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

  const selectedMove: MoveRecord | null =
    selectedPly > 0 ? (moves[selectedPly - 1] ?? null) : null;
  const gameFen = selectedMove ? selectedMove.fen_after : STARTING_FEN;

  // Debounced, abortable Stockfish eval for Explore mode
  useEffect(() => {
    if (!exploreMode) return undefined;

    const controller = new AbortController();
    setExploreLoading(true);
    setExploreError(null);

    const timer = window.setTimeout(() => {
      evaluatePositionUnified(exploreFen, undefined, 3, controller.signal)
        .then((res) => {
          if (!controller.signal.aborted) {
            setExploreEval(res);
          }
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") {
            return;
          }
          if (!controller.signal.aborted) {
            setExploreError(err instanceof Error ? err.message : "Evaluation failed.");
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setExploreLoading(false);
          }
        });
    }, 220);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [exploreMode, exploreFen]);

  // Keyboard navigation (disabled stepping while exploring)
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

      if (event.key === "f" || event.key === "F") {
        event.preventDefault();
        setFlipped((prev) => !prev);
        return;
      }

      if (exploreMode) return;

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
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [moves.length, exploreMode]);

  useEffect(() => {
    selectedCellRef.current?.scrollIntoView({
      block: "nearest",
      behavior: reducedMotion ? "auto" : "smooth",
    });
  }, [selectedPly, reducedMotion]);

  function enterExploreMode() {
    setExploreFen(gameFen);
    setExploreLastMoveUci(selectedMove ? selectedMove.uci : null);
    setExploreMovesSan([]);
    setExploreEval(null);
    setExploreError(null);
    setExploreMode(true);
  }

  function exitExploreMode() {
    setExploreMode(false);
    setExploreMovesSan([]);
    setExploreEval(null);
    setExploreError(null);
  }

  function handleFindMoveDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (!selectedMove || !targetSquare || sourceSquare === targetSquare) {
      return false;
    }
    try {
      const board = new Chess(selectedMove.fen_before);
      const moved = board.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: "q",
      });
      if (!moved) return false;
      const uci = `${moved.from}${moved.to}${moved.promotion ?? ""}`;
      if (selectedMove.best_uci && uci === selectedMove.best_uci) {
        setFindAttemptNote((prev) => ({
          ...prev,
          [selectedMove.ply]: `Matched Stockfish top choice (${moved.san}).`,
        }));
        setRevealedPlies((prev) => ({ ...prev, [selectedMove.ply]: true }));
      } else if (uci === selectedMove.uci) {
        setFindAttemptNote((prev) => ({
          ...prev,
          [selectedMove.ply]: `${moved.san} was played in the game. Try another move or reveal.`,
        }));
      } else {
        setFindAttemptNote((prev) => ({
          ...prev,
          [selectedMove.ply]: `Tried ${moved.san}. Keep looking or reveal Stockfish's preference.`,
        }));
      }
      return true;
    } catch {
      return false;
    }
  }

  function activateFindMoveForPly(ply: number) {
    if (exploreMode) exitExploreMode();
    setFindMoveMode(true);
    setRevealedPlies((prev) => {
      const next = { ...prev };
      delete next[ply];
      return next;
    });
  }

  function handleExploreDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (!exploreMode || !targetSquare || sourceSquare === targetSquare) {
      return false;
    }
    try {
      const board = new Chess(exploreFen);
      const moved = board.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: "q",
      });
      if (!moved) return false;
      setExploreFen(board.fen());
      setExploreLastMoveUci(`${moved.from}${moved.to}${moved.promotion ?? ""}`);
      setExploreMovesSan((prev) => [...prev, moved.san]);
      return true;
    } catch {
      return false;
    }
  }

  async function handleAnalyzeGame() {
    if (!game) return;
    setQueuing(true);
    setError(null);
    if (ENGINE_MODE === "browser") {
      try {
        setBrowserProgress(0);
        await analyzeGameInBrowser(game.id, (done, total) => {
          setBrowserProgress(done / Math.max(1, total));
        });
        setBrowserProgress(null);
        await loadGame();
      } catch (err) {
        setBrowserProgress(null);
        setError(err instanceof Error ? err.message : "Browser Stockfish analysis failed.");
      } finally {
        setQueuing(false);
      }
      return;
    }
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

  async function handleGoDeeper() {
    if (!game || !selectedMove) return;
    setExplainingDeep(true);
    try {
      const res = await api.explainMove(game.id, selectedMove.ply, true);
      setCoachOverrides((prev) => ({ ...prev, [selectedMove.ply]: res }));
    } catch {
      // Fall back to existing template/coach note silently.
    } finally {
      setExplainingDeep(false);
    }
  }

  async function handleAskSubmit(event: FormEvent) {
    event.preventDefault();
    if (!askQuestion.trim()) return;
    setAsking(true);
    setAskError(null);
    try {
      const res = await api.askPosition(displayFen, askQuestion.trim());
      setAskAnswer(res);
    } catch (err) {
      setAskError(err instanceof ApiError ? err.message : "Unable to answer question.");
    } finally {
      setAsking(false);
    }
  }

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  if (loading) {
    return <SkeletonWorkspace />;
  }

  if (error || !game) {
    return (
      <section className={`${styles.errorWrap} bp-fade-in`}>
        <Link to="/games" className="btn btn-secondary btn-sm">
          Back to Games
        </Link>
        <p className={styles.errorText}>{error || "Game not found."}</p>
      </section>
    );
  }

  const isAnalyzed = game.analysis_status === "done";
  const isBusy =
    browserProgress !== null ||
    game.analysis_status === "queued" ||
    game.analysis_status === "running";
  const effectiveProgress = browserProgress ?? activeJob?.progress ?? 0;

  const isMyMistake = Boolean(
    isAnalyzed &&
      selectedMove &&
      (!game.my_color || selectedMove.color === game.my_color) &&
      (selectedMove.classification === "mistake" ||
        selectedMove.classification === "blunder" ||
        selectedMove.missed_win)
  );
  const hiddenForFindMove = Boolean(
    !exploreMode && findMoveMode && isMyMistake && selectedMove && !revealedPlies[selectedMove.ply]
  );

  const orientation: "white" | "black" = flipped ? "black" : "white";
  const prevMove = selectedPly >= 2 ? (moves[selectedPly - 2] ?? null) : null;
  const displayFen = exploreMode
    ? exploreFen
    : hiddenForFindMove && selectedMove
      ? selectedMove.fen_before
      : gameFen;
  const lastMoveUci = exploreMode
    ? exploreLastMoveUci
    : hiddenForFindMove
      ? prevMove?.uci ?? null
      : selectedMove
        ? selectedMove.uci
        : null;

  const exploreTopLine = exploreEval?.lines?.[0] ?? null;

  const showBestArrow =
    !exploreMode &&
    !hiddenForFindMove &&
    Boolean(
      selectedMove &&
        isInaccuracyOrWorse(selectedMove.classification) &&
        selectedMove.best_uci
    );
  const bestMoveArrowUci = exploreMode
    ? exploreTopLine?.move_uci || null
    : showBestArrow && selectedMove
      ? selectedMove.best_uci
      : null;

  const players = resolvePlayers(game);
  const topColor: "white" | "black" = orientation === "white" ? "black" : "white";
  const bottomColor: "white" | "black" = orientation === "white" ? "white" : "black";
  const topPlayer = players[topColor];
  const bottomPlayer = players[bottomColor];
  const topClock = clockAtPly(moves, selectedPly, topColor, game.base_seconds);
  const bottomClock = clockAtPly(moves, selectedPly, bottomColor, game.base_seconds);

  const whiteWinPct = exploreMode
    ? exploreTopLine
      ? cpToWhiteWinPct(exploreTopLine.cp, exploreTopLine.mate, exploreFen)
      : 50
    : hiddenForFindMove && selectedMove
      ? cpToWhiteWinPct(selectedMove.eval_before_cp, selectedMove.mate_before, selectedMove.fen_before)
      : selectedMove
        ? whiteWinPctAfterMove(selectedMove)
        : 50;

  const evalLabel = exploreMode
    ? exploreTopLine
      ? formatEvalWhite(exploreTopLine.cp, exploreTopLine.mate)
      : "..."
    : hiddenForFindMove && selectedMove
      ? formatEvalWhite(selectedMove.eval_before_cp, selectedMove.mate_before)
      : selectedMove
        ? formatEvalWhite(selectedMove.eval_after_cp, selectedMove.mate_after)
        : "0.00";

  const moveRows: Array<{ moveNum: number; white?: MoveRecord; black?: MoveRecord }> = [];
  for (let i = 0; i < moves.length; i += 2) {
    moveRows.push({
      moveNum: Math.floor(i / 2) + 1,
      white: moves[i],
      black: moves[i + 1],
    });
  }

  const topLines = selectedMove ? parseTopEvalLines(selectedMove.best_line_json) : [];
  const pvSan =
    selectedMove && topLines[0]?.pv?.length
      ? uciLineToSan(selectedMove.fen_before, topLines[0].pv, 5)
      : "";

  const explorePvSan =
    exploreTopLine?.pv?.length ? uciLineToSan(exploreFen, exploreTopLine.pv, 5) : "";
  const exploreBestSan =
    exploreTopLine?.move_uci ? uciLineToSan(exploreFen, [exploreTopLine.move_uci], 1) : "";

  const selectedFacts = selectedMove ? parseFacts(selectedMove.facts_json) : {};
  const blunderLabel =
    selectedMove?.blunder_category
      ? formatBlunderCategoryLabel(selectedMove.blunder_category, selectedFacts.tactic_subtype)
      : null;

  const moveTitle = exploreMode
    ? "Explore position"
    : selectedMove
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
                ? `Analyzing ${Math.round(effectiveProgress * 100)}%`
                : queuing
                  ? "Queuing..."
                  : "Analyze this game"}
            </button>
          )}
          <button
            type="button"
            className={findMoveMode ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
            disabled={!isAnalyzed}
            onClick={() => {
              if (exploreMode) exitExploreMode();
              setFindMoveMode((v) => !v);
            }}
          >
            Find the move
          </button>
          <button
            type="button"
            className={exploreMode ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
            onClick={exploreMode ? exitExploreMode : enterExploreMode}
          >
            {exploreMode ? "Back to game" : "Explore"}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void api.downloadExportPgn(game.id)}
          >
            Export PGN
          </button>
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
                fen={displayFen}
                orientation={orientation}
                lastMoveUci={lastMoveUci}
                bestMoveArrowUci={bestMoveArrowUci}
                accentColor={bestArrowColor}
                allowDragging={exploreMode || hiddenForFindMove}
                isCapture={Boolean(!exploreMode && !hiddenForFindMove && selectedMove?.san.includes("x"))}
                onPieceDrop={exploreMode ? handleExploreDrop : handleFindMoveDrop}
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
                disabled={exploreMode || selectedPly === 0}
                aria-label="First position (Home)"
              >
                <StepFirstIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly((p) => Math.max(0, p - 1))}
                disabled={exploreMode || selectedPly === 0}
                aria-label="Previous move (Left arrow)"
              >
                <StepPrevIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly((p) => Math.min(moves.length, p + 1))}
                disabled={exploreMode || selectedPly >= moves.length}
                aria-label="Next move (Right arrow)"
              >
                <StepNextIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedPly(moves.length)}
                disabled={exploreMode || selectedPly >= moves.length}
                aria-label="Final position (End)"
              >
                <StepLastIcon />
              </button>
            </div>
            <span className={`mono ${styles.plyCounter}`}>
              {exploreMode ? `Explore · ${exploreMovesSan.length} moves` : `Ply ${selectedPly} / ${moves.length}`}
            </span>
          </div>

          <EvalGraph
            moves={moves}
            myColor={game.my_color}
            selectedPly={selectedPly}
            onSelectPly={(ply) => {
              if (exploreMode) exitExploreMode();
              setSelectedPly(ply);
            }}
          />

          <ClockGraph
            clockSummary={game.clock_summary}
            totalPlies={moves.length}
            selectedPly={selectedPly}
            onSelectPly={(ply) => {
              if (exploreMode) exitExploreMode();
              setSelectedPly(ply);
            }}
          />
        </div>

        <aside className={styles.sideColumn}>
          {game.game_summary ? (
            <div className={`panel ${styles.summaryPanel} bp-slide-up`}>
              <div className={styles.panelHeader}>
                <span className="section-label">Game summary</span>
                <span className={styles.coachBadge}>
                  <span className={styles.coachDot} />
                  <span>Coach note</span>
                </span>
              </div>
              <div className={styles.summaryBody}>
                {game.game_summary.strengths.length > 0 && (
                  <p className={styles.summaryLine}>
                    <strong>Strengths:</strong> {game.game_summary.strengths.join(" ")}
                  </p>
                )}
                {game.game_summary.recurring_problems.length > 0 && (
                  <ul className={styles.summaryList}>
                    {game.game_summary.recurring_problems.map((prob, i) => (
                      <li key={i}>{prob}</li>
                    ))}
                  </ul>
                )}
                {game.game_summary.practice_focus && (
                  <p className={styles.summaryLine}>
                    <strong>Practice:</strong> {game.game_summary.practice_focus}
                  </p>
                )}
              </div>
            </div>
          ) : llmUsage && !llmUsage.configured ? (
            <div className={`panel ${styles.summaryPanel}`}>
              <div className={styles.summaryBody}>
                <p className={styles.muted}>
                  No LLM provider is configured. Showing deterministic engine templates only.
                </p>
              </div>
            </div>
          ) : null}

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
                        const isSelected = !exploreMode && mv.ply === selectedPly;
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
                              onClick={() => {
                                if (exploreMode) exitExploreMode();
                                setSelectedPly(mv.ply);
                              }}
                            >
                              <span className={styles.sanText}>{mv.san}</span>
                              {showQuietMarker && (
                                <span
                                  className={`mono ${styles.moveMarker}`}
                                  style={{
                                    color: classificationTextColorVar(mv.classification),
                                  }}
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
              <h2 className={styles.moveHeading}>
                {hiddenForFindMove && selectedMove
                  ? `Before ${moveTitle}`
                  : moveTitle}
              </h2>
              {!exploreMode && !hiddenForFindMove && (
                <div className={styles.tagRow}>
                  {selectedMove?.classification && (
                    <span
                      className={styles.clsTag}
                      style={{
                        color: classificationTextColorVar(selectedMove.classification),
                      }}
                    >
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
                    <span
                      className={styles.clsTag}
                      style={{ color: "var(--class-missed-win-text)" }}
                    >
                      <span
                        className={styles.clsDot}
                        style={{ backgroundColor: "var(--cls-missed-win)" }}
                      />
                      <span>missed win</span>
                    </span>
                  )}
                </div>
              )}
            </div>

            {exploreMode ? (
              <div className={`${styles.explainDetails} bp-fade-in`}>
                <p className={styles.explainBody}>
                  Drag pieces on the board to test legal variations from this position.
                </p>
                {exploreMovesSan.length > 0 && (
                  <p className={`mono ${styles.pvLine} bp-fade-in`}>
                    Line: {exploreMovesSan.join(" ")}
                  </p>
                )}
                {exploreLoading ? (
                  <p className={`${styles.muted} ${styles.inlineStatus}`}>
                    <SpinnerIcon size={12} />
                    <span>Evaluating position with Stockfish...</span>
                  </p>
                ) : exploreError ? (
                  <p className={styles.errorText}>{exploreError}</p>
                ) : exploreTopLine ? (
                  <div className={`${styles.enginePref} bp-fade-in`}>
                    <div className={styles.evalDiffRow}>
                      <span className="section-label">Eval (depth {exploreEval?.depth})</span>
                      <span className="mono">
                        {formatEvalWhite(exploreTopLine.cp, exploreTopLine.mate)}
                      </span>
                    </div>
                    {exploreBestSan && (
                      <span className={styles.prefLabel}>
                        Best reply: <strong className={styles.prefSan}>{exploreBestSan}</strong>
                      </span>
                    )}
                    {explorePvSan && <p className={`mono ${styles.pvLine}`}>{explorePvSan}</p>}
                  </div>
                ) : null}
                <div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={exitExploreMode}
                  >
                    Back to game
                  </button>
                </div>
              </div>
            ) : !isAnalyzed ? (
              <div className={styles.unanalyzedBox}>
                <p className={styles.explainBody}>
                  This game has not been analyzed by Stockfish yet. Run analysis to populate
                  move evaluations, classifications, facts, and explanations.
                </p>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={queuing || isBusy}
                  onClick={handleAnalyzeGame}
                >
                  {isBusy
                    ? `Analyzing (${Math.round(effectiveProgress * 100)}%)...`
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
            ) : hiddenForFindMove ? (
              <div className={`${styles.findMoveBox} bp-fade-in`}>
                <span className="section-label">Find a better move</span>
                <p className={styles.explainBody}>
                  The best move and explanation for {selectedMove.color} on move{" "}
                  {Math.ceil(selectedMove.ply / 2)} are hidden. Drag a piece from the position
                  before your move or reveal the engine note.
                </p>
                {findAttemptNote[selectedMove.ply] && (
                  <p className={`mono ${styles.findFeedback} bp-slide-down`}>
                    {findAttemptNote[selectedMove.ply]}
                  </p>
                )}
                <div className={styles.coachActions}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() =>
                      setRevealedPlies((prev) => ({ ...prev, [selectedMove.ply]: true }))
                    }
                  >
                    Reveal solution
                  </button>
                </div>
              </div>
            ) : (
              <div className={styles.explainDetails}>
                {findAttemptNote[selectedMove.ply] && (
                  <p className={`mono ${styles.findSolvedNote}`}>
                    {findAttemptNote[selectedMove.ply]}
                  </p>
                )}
                {(blunderLabel || selectedFacts.time_pressure) && (
                  <div className={styles.taxonomyRow}>
                    {blunderLabel && (
                      <span className={styles.taxonomyLabel}>{blunderLabel}</span>
                    )}
                    {selectedFacts.time_pressure && (
                      <span className={styles.timePressureLabel}>time pressure</span>
                    )}
                  </div>
                )}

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

                <p className={styles.explainBody}>
                  {selectedMove.template_text || buildFallbackSentence(selectedMove)}
                </p>

                {(() => {
                  const override = coachOverrides[selectedMove.ply];
                  const coach =
                    override && override.source === "coach"
                      ? override
                      : selectedMove.coach_explanation;

                  return (
                    <>
                      {coach && (
                        <div key={`coach-${selectedMove.ply}-${coach.explanation.slice(0, 16)}`} className={`${styles.coachNoteBox} bp-fade-in`}>
                          <div className={styles.coachNoteHeader}>
                            <span className={styles.coachBadge}>
                              <span className={styles.coachDot} />
                              <span>Coach note</span>
                            </span>
                            {coach.provider && (
                              <span className={`mono ${styles.muted}`}>{coach.provider}</span>
                            )}
                          </div>
                          <p className={styles.coachText}>{coach.explanation}</p>
                          {coach.lesson && (
                            <p className={styles.coachLesson}>Lesson: {coach.lesson}</p>
                          )}
                        </div>
                      )}

                      {(llmUsage?.configured || isMyMistake) && (
                        <div className={styles.coachActions}>
                          {llmUsage?.configured && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              disabled={explainingDeep}
                              onClick={handleGoDeeper}
                            >
                              {explainingDeep ? "Thinking..." : "Go deeper"}
                            </button>
                          )}
                          {isMyMistake && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => activateFindMoveForPly(selectedMove.ply)}
                            >
                              Find a better move
                            </button>
                          )}
                        </div>
                      )}
                    </>
                  );
                })()}
              </div>
            )}

            <form className={styles.askForm} onSubmit={handleAskSubmit}>
              <label htmlFor="ask-position" className="section-label">
                Ask about this position
              </label>
              <div className={styles.askRow}>
                <input
                  id="ask-position"
                  type="text"
                  className="input"
                  value={askQuestion}
                  onChange={(e) => setAskQuestion(e.target.value)}
                  placeholder="Why not capture on d5?"
                />
                <button
                  type="submit"
                  className="btn btn-secondary btn-sm"
                  disabled={asking || !askQuestion.trim()}
                >
                  {asking ? "..." : "Ask"}
                </button>
              </div>
              {askError && <p className={`${styles.errorText} bp-slide-down`}>{askError}</p>}
              {askAnswer && (
                <div className={`${styles.askAnswer} bp-slide-down`}>
                  <span className={styles.coachBadge}>
                    <span className={styles.coachDot} />
                    <span>{askAnswer.source === "coach" ? "Coach note" : "Engine note"}</span>
                  </span>
                  <p className={styles.coachText}>{askAnswer.answer}</p>
                </div>
              )}
            </form>
          </div>
        </aside>
      </div>
    </section>
  );
}
