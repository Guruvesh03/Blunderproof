import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ChessBoardView } from "../components/ChessBoardView";
import { ClockGraph } from "../components/ClockGraph";
import { EvalBar } from "../components/EvalBar";
import { EvalGraph } from "../components/EvalGraph";
import { FocusShell } from "../components/FocusShell";
import { SkeletonWorkspace, SpinnerIcon } from "../components/MotionPrimitives";
import {
  consumeFocusHintShouldShow,
  readInitialFocusMode,
  toggleDocumentFullscreen,
  writeStoredFocusMode,
} from "../lib/focusMode";
import { handleReviewKeyDown, scrollRowWithin } from "../lib/scroll";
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
  type EvalLine,
  type EvalResponse,
  type ExplainMoveResponse,
  type GameDetail,
  type LlmUsageResponse,
  type MoveRecord,
  type PrecomputedEvalUpload,
  type ReviewSummaryResponse,
} from "../lib/api";
import {
  buildFallbackSentence,
  classificationColorVar,
  classificationMarker,
  classificationTextColorVar,
  formatClockMs,
  formatEvalWhite,
  highlightColorVar,
  highlightMarker,
  highlightTextColorVar,
  isInaccuracyOrWorse,
  parseTopEvalLines,
  uciLineToSan,
  whiteWinPctAfterMove,
} from "../lib/chessFormat";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import styles from "./ReviewPage.module.css";

const STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const EXPLORE_EVAL_DEPTH = 12;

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

interface PreviewState {
  baseFen: string;
  pvUcis: string[];
  sanMoves: string[];
  step: number;
  evalStr: string;
  lineIndex: number;
  fromExplore: boolean;
}

type KeyMomentFilter = "all" | "mine" | "opponent";
type FocusTab = "moves" | "keys" | "lines" | "summary";
type FocusGraphMode = "eval" | "clock";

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

function computePreviewPosition(
  baseFen: string,
  pvUcis: string[],
  step: number
): { fen: string; lastMoveUci: string | null } {
  const chess = new Chess(baseFen);
  let lastMoveUci: string | null = null;
  const clamped = Math.max(0, Math.min(pvUcis.length, step));
  for (let i = 0; i < clamped; i += 1) {
    const uci = pvUcis[i];
    if (!uci || uci.length < 4) break;
    const mv = chess.move({
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      promotion: uci.length > 4 ? uci[4] : undefined,
    });
    if (!mv) break;
    lastMoveUci = uci;
  }
  return { fen: chess.fen(), lastMoveUci };
}

function fmtPhaseAcc(val: number | null | undefined): string {
  return val === null || val === undefined ? "—" : `${val.toFixed(1)}%`;
}

function formatKeyMomentReason(reasons: string[]): string {
  if (reasons.includes("unpunished_blunder")) return "unpunished blunder";
  if (reasons.includes("blunder")) return "blunder";
  if (reasons.includes("missed_win")) return "missed win";
  if (reasons.includes("mistake")) return "mistake";
  if (reasons.includes("big_swing")) return "swing";
  return reasons[0]?.replace(/_/g, " ") || "";
}

export function ReviewPage({ theme }: ReviewPageProps) {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const gameId = Number(id);
  const requestedPlyRaw = searchParams.get("ply");

  const [game, setGame] = useState<GameDetail | null>(null);
  const [reviewSummary, setReviewSummary] = useState<ReviewSummaryResponse | null>(null);
  const [showHighlights, setShowHighlights] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPly, setSelectedPly] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [orientationInit, setOrientationInit] = useState(false);
  const [activeJob, setActiveJob] = useState<AnalysisJob | null>(null);
  const [queuing, setQueuing] = useState(false);
  const [browserProgress, setBrowserProgress] = useState<number | null>(null);

  // Key-moment filter & Focus mode state
  const [keyFilter, setKeyFilter] = useState<KeyMomentFilter>("all");
  const [focusMode, setFocusMode] = useState<boolean>(() => readInitialFocusMode(searchParams));
  const [focusTab, setFocusTab] = useState<FocusTab>("moves");
  const [focusGraphMode, setFocusGraphMode] = useState<FocusGraphMode>("eval");
  const [showHintsPopover, setShowHintsPopover] = useState(false);
  const [showEscHint, setShowEscHint] = useState(false);

  const setFocusEnabled = useCallback(
    (next: boolean) => {
      setFocusMode(next);
      writeStoredFocusMode(next);
      setShowHintsPopover(false);
      if (next) {
        setShowEscHint(consumeFocusHintShouldShow());
      }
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

  // Auto-play state
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [autoPlaySpeedMs, setAutoPlaySpeedMs] = useState(1000);
  const [pauseAtKeyMoments, setPauseAtKeyMoments] = useState(true);

  // Engine line Preview state (never alters game state)
  const [preview, setPreview] = useState<PreviewState | null>(null);

  // Explore ("what-if") state
  const [exploreMode, setExploreMode] = useState(false);
  const [exploreFen, setExploreFen] = useState(STARTING_FEN);
  const [exploreLastMoveUci, setExploreLastMoveUci] = useState<string | null>(null);
  const [exploreMovesSan, setExploreMovesSan] = useState<string[]>([]);
  const [exploreEval, setExploreEval] = useState<EvalResponse | null>(null);
  const [exploreLoading, setExploreLoading] = useState(false);
  const [exploreError, setExploreError] = useState<string | null>(null);

  // Find the move / "Try again" state on mistakes
  const [findMoveMode, setFindMoveMode] = useState(false);
  const [revealedPlies, setRevealedPlies] = useState<Record<number, boolean>>({});
  const [findAttemptNote, setFindAttemptNote] = useState<Record<number, string>>({});
  const [findSolvedPlies, setFindSolvedPlies] = useState<Record<number, boolean>>({});
  const [gradingTryAgain, setGradingTryAgain] = useState(false);

  // LLM coach notes & Ask state
  const [llmUsage, setLlmUsage] = useState<LlmUsageResponse | null>(null);
  const [coachOverrides, setCoachOverrides] = useState<Record<number, ExplainMoveResponse>>({});
  const [explainingDeep, setExplainingDeep] = useState(false);
  const [askQuestion, setAskQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askAnswer, setAskAnswer] = useState<AskResponse | null>(null);
  const [askError, setAskError] = useState<string | null>(null);

  const selectedCellRef = useRef<HTMLButtonElement | null>(null);
  const moveListScrollRef = useRef<HTMLDivElement | null>(null);
  const focusContainerRef = useRef<HTMLDivElement | null>(null);
  const plyInitKeyRef = useRef<string | null>(null);

  const loadGame = useCallback(async () => {
    if (!Number.isFinite(gameId) || gameId <= 0) {
      setError("Invalid game ID.");
      setLoading(false);
      return;
    }
    try {
      const [detail, summary] = await Promise.all([
        api.getGame(gameId),
        api.getReviewSummary(gameId).catch(() => null),
      ]);
      setGame(detail);
      setReviewSummary(summary);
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
    setAutoPlaying(false);
    setPreview(null);
    setExploreMode(false);
    setFindMoveMode(false);
    setRevealedPlies({});
    setFindAttemptNote({});
    setFindSolvedPlies({});
    setCoachOverrides({});
    setAskAnswer(null);
    setAskError(null);
    setLoading(true);
    void loadGame();
    api.getLlmUsage().then(setLlmUsage).catch(() => {});
    api
      .getSettings()
      .then((s) => setShowHighlights(s.show_highlights ?? true))
      .catch(() => {});
  }, [loadGame]);

  useEffect(() => {
    if (game && !orientationInit) {
      setFlipped(game.my_color === "black");
      setOrientationInit(true);
    }
  }, [game, orientationInit]);

  // Exit preview mode whenever the user navigates to another game move
  useEffect(() => {
    setPreview(null);
  }, [selectedPly]);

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

  const allKeyMoments = useMemo(
    () => reviewSummary?.key_moments ?? [],
    [reviewSummary]
  );

  const filteredKeyMoments = useMemo(() => {
    if (keyFilter === "all") return allKeyMoments;
    return allKeyMoments.filter((km) => km.owner === keyFilter);
  }, [allKeyMoments, keyFilter]);

  const allKeyMomentPlySet = useMemo(
    () => new Set(allKeyMoments.map((km) => km.ply)),
    [allKeyMoments]
  );

  const jumpPrevKeyMoment = useCallback(() => {
    const candidates = filteredKeyMoments.filter((km) => km.ply < selectedPly);
    if (candidates.length > 0) {
      setAutoPlaying(false);
      setExploreMode(false);
      setPreview(null);
      setSelectedPly(candidates[candidates.length - 1].ply);
    }
  }, [filteredKeyMoments, selectedPly]);

  const jumpNextKeyMoment = useCallback(() => {
    const next = filteredKeyMoments.find((km) => km.ply > selectedPly);
    if (next) {
      setAutoPlaying(false);
      setExploreMode(false);
      setPreview(null);
      setSelectedPly(next.ply);
    }
  }, [filteredKeyMoments, selectedPly]);

  // Auto-play timer (stops at end and optionally pauses at key moments)
  useEffect(() => {
    if (!autoPlaying || exploreMode || preview || moves.length === 0) {
      return undefined;
    }
    if (selectedPly >= moves.length) {
      setAutoPlaying(false);
      return undefined;
    }

    const timer = window.setTimeout(() => {
      setSelectedPly((prev) => {
        const next = Math.min(moves.length, prev + 1);
        if (next >= moves.length) {
          setAutoPlaying(false);
        } else if (pauseAtKeyMoments && allKeyMomentPlySet.has(next)) {
          setAutoPlaying(false);
        }
        return next;
      });
    }, autoPlaySpeedMs);

    return () => window.clearTimeout(timer);
  }, [
    autoPlaying,
    autoPlaySpeedMs,
    pauseAtKeyMoments,
    allKeyMomentPlySet,
    exploreMode,
    preview,
    selectedPly,
    moves.length,
  ]);

  // Debounced, abortable Stockfish eval for Explore mode (depth 12, multipv 3)
  useEffect(() => {
    if (!exploreMode) return undefined;

    const controller = new AbortController();
    setExploreLoading(true);
    setExploreError(null);

    const timer = window.setTimeout(() => {
      evaluatePositionUnified(exploreFen, EXPLORE_EVAL_DEPTH, 3, controller.signal)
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

  // Keyboard navigation (delegated to shared helper; never double-handles Space on buttons)
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      handleReviewKeyDown(event, {
        disabledForExplore: exploreMode,
        isPreview: Boolean(preview),
        isFocusMode: focusMode,
        isFullscreen: Boolean(document.fullscreenElement),
        onFlip: () => setFlipped((prev) => !prev),
        onToggleFocus: () => setFocusEnabled(!focusMode),
        onExitFullscreen: () => {
          void document.exitFullscreen?.().catch(() => {});
        },
        onExitFocus: () => setFocusEnabled(false),
        onExitPreview: () => setPreview(null),
        onPreviewPrev: () =>
          setPreview((prev) => (prev ? { ...prev, step: Math.max(0, prev.step - 1) } : null)),
        onPreviewNext: () =>
          setPreview((prev) =>
            prev ? { ...prev, step: Math.min(prev.pvUcis.length, prev.step + 1) } : null
          ),
        onToggleAutoPlay: () =>
          setAutoPlaying((prev) => {
            if (!prev && selectedPly >= moves.length) {
              setSelectedPly(0);
            }
            return !prev;
          }),
        onPrevPly: () => {
          setAutoPlaying(false);
          setSelectedPly((p) => Math.max(0, p - 1));
        },
        onNextPly: () => {
          setAutoPlaying(false);
          setSelectedPly((p) => Math.min(moves.length, p + 1));
        },
        onFirstPly: () => {
          setAutoPlaying(false);
          setSelectedPly(0);
        },
        onLastPly: () => {
          setAutoPlaying(false);
          setSelectedPly(moves.length);
        },
        onPrevKeyMoment: jumpPrevKeyMoment,
        onNextKeyMoment: jumpNextKeyMoment,
      });
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    moves.length,
    exploreMode,
    preview,
    focusMode,
    selectedPly,
    jumpNextKeyMoment,
    jumpPrevKeyMoment,
    setFocusEnabled,
  ]);

  // Keep selected move visible inside ONLY the move-list container (never scrolls the window).
  useEffect(() => {
    scrollRowWithin(moveListScrollRef.current, selectedCellRef.current);
  }, [selectedPly, focusMode, focusTab]);

  function enterExploreMode() {
    setAutoPlaying(false);
    setPreview(null);
    setExploreFen(gameFen);
    setExploreLastMoveUci(selectedMove ? selectedMove.uci : null);
    setExploreMovesSan([]);
    setExploreEval(null);
    setExploreError(null);
    setExploreMode(true);
  }

  function exitExploreMode() {
    setPreview(null);
    setExploreMode(false);
    setExploreMovesSan([]);
    setExploreEval(null);
    setExploreError(null);
  }

  function enterLinePreview(
    baseFen: string,
    line: EvalLine,
    lineIndex: number,
    fromExplore: boolean
  ) {
    const pv = line.pv && line.pv.length > 0 ? line.pv : line.move_uci ? [line.move_uci] : [];
    if (pv.length === 0) return;
    setAutoPlaying(false);
    const sanStr = uciLineToSan(baseFen, pv, pv.length);
    const sanMoves = sanStr ? sanStr.split(/\s+/) : pv;
    setPreview({
      baseFen,
      pvUcis: pv,
      sanMoves,
      step: 1,
      evalStr: formatEvalWhite(line.cp, line.mate),
      lineIndex,
      fromExplore,
    });
  }

  async function evaluateTryAgainMove(targetMove: MoveRecord, uci: string) {
    if (!game) return;
    setGradingTryAgain(true);
    try {
      let browserEvals: PrecomputedEvalUpload[] | undefined;
      if (ENGINE_MODE === "browser") {
        const bAfter = new Chess(targetMove.fen_before);
        bAfter.move({
          from: uci.slice(0, 2),
          to: uci.slice(2, 4),
          promotion: uci.length > 4 ? uci[4] : undefined,
        });
        const evalRes = await evaluatePositionUnified(bAfter.fen(), 12, 1);
        browserEvals = [{ fen: bAfter.fen(), depth: 12, lines: evalRes.lines }];
      }
      const res = await api.tryAgainMove(game.id, targetMove.ply, uci, browserEvals);
      setFindAttemptNote((prev) => ({
        ...prev,
        [targetMove.ply]: res.reason,
      }));
      if (res.accepted) {
        setFindSolvedPlies((prev) => ({ ...prev, [targetMove.ply]: true }));
        setRevealedPlies((prev) => ({ ...prev, [targetMove.ply]: true }));
      }
    } catch (err) {
      // Fallback gracefully to direct best_uci comparison if live engine is unavailable.
      if (targetMove.best_uci && uci === targetMove.best_uci) {
        setFindAttemptNote((prev) => ({
          ...prev,
          [targetMove.ply]: `Matched Stockfish's top choice (${targetMove.best_san || uci}).`,
        }));
        setFindSolvedPlies((prev) => ({ ...prev, [targetMove.ply]: true }));
        setRevealedPlies((prev) => ({ ...prev, [targetMove.ply]: true }));
      } else {
        setFindAttemptNote((prev) => ({
          ...prev,
          [targetMove.ply]:
            err instanceof ApiError
              ? err.message
              : "Could not score that move right now. Try another move or reveal the best line.",
        }));
      }
    } finally {
      setGradingTryAgain(false);
    }
  }

  function handleFindMoveDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (!selectedMove || !targetSquare || sourceSquare === targetSquare || gradingTryAgain) {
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
      void evaluateTryAgainMove(selectedMove, uci);
      return true;
    } catch {
      return false;
    }
  }

  function activateFindMoveForPly(ply: number) {
    setAutoPlaying(false);
    setPreview(null);
    if (exploreMode) exitExploreMode();
    setFindMoveMode(true);
    setRevealedPlies((prev) => {
      const next = { ...prev };
      delete next[ply];
      return next;
    });
    setFindSolvedPlies((prev) => {
      const next = { ...prev };
      delete next[ply];
      return next;
    });
    setFindAttemptNote((prev) => {
      const next = { ...prev };
      delete next[ply];
      return next;
    });
  }

  function handleExploreDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (!exploreMode || preview || !targetSquare || sourceSquare === targetSquare) {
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

  const previewPosition = useMemo(() => {
    if (!preview) return null;
    try {
      return computePreviewPosition(preview.baseFen, preview.pvUcis, preview.step);
    } catch {
      return null;
    }
  }, [preview]);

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
    !exploreMode && !preview && findMoveMode && isMyMistake && selectedMove && !revealedPlies[selectedMove.ply]
  );

  const orientation: "white" | "black" = flipped ? "black" : "white";
  const prevMove = selectedPly >= 2 ? (moves[selectedPly - 2] ?? null) : null;
  const displayFen = previewPosition
    ? previewPosition.fen
    : exploreMode
      ? exploreFen
      : hiddenForFindMove && selectedMove
        ? selectedMove.fen_before
        : gameFen;
  const lastMoveUci = previewPosition
    ? previewPosition.lastMoveUci
    : exploreMode
      ? exploreLastMoveUci
      : hiddenForFindMove
        ? prevMove?.uci ?? null
        : selectedMove
          ? selectedMove.uci
          : null;

  const exploreLines = (exploreEval?.lines ?? []).slice(0, 3);
  const exploreTopLine = exploreLines[0] ?? null;

  const showBestArrow =
    !preview &&
    !exploreMode &&
    !hiddenForFindMove &&
    Boolean(
      selectedMove &&
        isInaccuracyOrWorse(selectedMove.classification) &&
        selectedMove.best_uci
    );
  const bestMoveArrowUci = preview
    ? null
    : exploreMode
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

  const evalLabel = preview
    ? preview.evalStr
    : exploreMode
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

  const topLines = selectedMove ? parseTopEvalLines(selectedMove.best_line_json).slice(0, 3) : [];
  const selectedFacts = selectedMove ? parseFacts(selectedMove.facts_json) : {};
  const blunderLabel =
    selectedMove?.blunder_category
      ? formatBlunderCategoryLabel(selectedMove.blunder_category, selectedFacts.tactic_subtype)
      : null;

  const moveTitle = preview
    ? `Preview line ${preview.lineIndex + 1}`
    : exploreMode
      ? "Explore position"
      : selectedMove
        ? `${Math.ceil(selectedMove.ply / 2)}${selectedMove.color === "white" ? "." : "..."} ${selectedMove.san}`
        : "Starting position";

  const hasPrevKey = filteredKeyMoments.some((km) => km.ply < selectedPly);
  const hasNextKey = filteredKeyMoments.some((km) => km.ply > selectedPly);

  const summaryRows: Array<{ key: string; label: string; colorVar?: string }> = [
    ...(showHighlights
      ? [
          { key: "brilliant", label: "Brilliant (!!)", colorVar: "var(--class-brilliant-text)" },
          { key: "great", label: "Great (!)", colorVar: "var(--class-great-text)" },
        ]
      : []),
    { key: "best", label: "Best", colorVar: "var(--class-best-text)" },
    { key: "excellent", label: "Excellent", colorVar: "var(--class-excellent-text)" },
    { key: "good", label: "Good", colorVar: "var(--class-good-text)" },
    { key: "book", label: "Book", colorVar: "var(--class-book-text)" },
    { key: "inaccuracy", label: "Inaccuracy", colorVar: "var(--class-inaccuracy-text)" },
    { key: "mistake", label: "Mistake", colorVar: "var(--class-mistake-text)" },
    { key: "blunder", label: "Blunder", colorVar: "var(--class-blunder-text)" },
    { key: "missed_win", label: "Missed win", colorVar: "var(--class-missed-win-text)" },
  ];

  const gameDateStr = game.played_at
    ? new Date(game.played_at).toLocaleDateString()
    : null;
  const oppLabel = game.opponent_username
    ? `vs ${game.opponent_username}`
    : `${topPlayer.name} vs ${bottomPlayer.name}`;

  const renderMoveTable = (scrollClassName?: string) => (
    <div ref={moveListScrollRef} className={scrollClassName || styles.moveListScroll} style={scrollClassName ? { flex: 1, minHeight: 0, overflowY: "auto" } : undefined}>
      <table className={styles.moveTable}>
        <tbody>
          {moveRows.map((row) => (
            <tr key={row.moveNum}>
              <td className={`mono ${styles.moveNumCell}`}>{row.moveNum}.</td>
              {[row.white, row.black].map((mv, idx) => {
                if (!mv) {
                  return <td key={idx} className={styles.moveCell} />;
                }
                const isSelected = !exploreMode && !preview && mv.ply === selectedPly;
                const hlMarker = showHighlights ? highlightMarker(mv.highlight) : "";
                const marker = classificationMarker(mv.classification);
                const showQuietMarker =
                  !hlMarker && (marker === "?!" || marker === "?" || marker === "??");
                const isBook = !hlMarker && marker === "book";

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
                        setAutoPlaying(false);
                        setPreview(null);
                        if (exploreMode) exitExploreMode();
                        setSelectedPly(mv.ply);
                      }}
                    >
                      <span className={styles.sanText}>{mv.san}</span>
                      {hlMarker && (
                        <span
                          className={`mono ${styles.moveMarker}`}
                          style={{ color: highlightTextColorVar(mv.highlight) }}
                        >
                          {hlMarker}
                        </span>
                      )}
                      {showQuietMarker && (
                        <span
                          className={`mono ${styles.moveMarker}`}
                          style={{ color: classificationTextColorVar(mv.classification) }}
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
  );

  const renderKeyMomentsContent = () => (
    <>
      <div className={styles.chipRow} role="tablist" aria-label="Filter key moments">
        {(["all", "mine", "opponent"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={keyFilter === tab}
            className={
              keyFilter === tab
                ? `${styles.chipTab} ${styles.chipTabActive}`
                : styles.chipTab
            }
            onClick={() => setKeyFilter(tab)}
          >
            {tab === "all" ? "All" : tab === "mine" ? "Mine" : "Opponent"}
          </button>
        ))}
      </div>
      {filteredKeyMoments.length === 0 ? (
        <p className={styles.muted} style={{ marginTop: "8px" }}>
          No key moments match this filter.
        </p>
      ) : (
        <div className={styles.keyMomentList} style={{ maxHeight: "none" }}>
          {filteredKeyMoments.map((km) => (
            <button
              key={km.ply}
              type="button"
              className={
                km.ply === selectedPly && !exploreMode
                  ? `${styles.keyMomentBtn} ${styles.keyMomentBtnActive}`
                  : styles.keyMomentBtn
              }
              onClick={() => {
                setAutoPlaying(false);
                setPreview(null);
                if (exploreMode) exitExploreMode();
                setSelectedPly(km.ply);
              }}
            >
              <span className="mono">{km.label}</span>
              <span className={styles.keyMomentReason}>
                {formatKeyMomentReason(km.reasons)} · {km.abs_swing.toFixed(0)}%
              </span>
            </button>
          ))}
        </div>
      )}
    </>
  );

  const renderEngineLinesContent = () => {
    if (!selectedMove || topLines.length === 0) {
      return (
        <p className={styles.muted}>
          {isAnalyzed
            ? "Select a move to inspect the top 3 cached engine lines before it."
            : "Analyze this game to view engine lines."}
        </p>
      );
    }
    return (
      <div className={styles.engineLinesBox}>
        {topLines.map((ln, idx) => {
          const pvMoves = ln.pv?.length ? ln.pv : ln.move_uci ? [ln.move_uci] : [];
          const sanLine = uciLineToSan(selectedMove.fen_before, pvMoves, 6);
          const isActive = Boolean(preview && !preview.fromExplore && preview.lineIndex === idx);
          return (
            <button
              key={`${ln.move_uci}-${idx}`}
              type="button"
              className={
                isActive
                  ? `${styles.engineLineBtn} ${styles.engineLineBtnActive}`
                  : styles.engineLineBtn
              }
              onClick={() => enterLinePreview(selectedMove.fen_before, ln, idx, false)}
            >
              <span className={styles.engineLineEval}>{formatEvalWhite(ln.cp, ln.mate)}</span>
              <span className={styles.engineLineSan}>{sanLine || ln.move_uci}</span>
            </button>
          );
        })}
      </div>
    );
  };

  const renderSummaryTableContent = () => {
    if (!reviewSummary || !isAnalyzed) {
      return <p className={styles.muted}>Analyze this game to see the full review summary.</p>;
    }
    return (
      <div>
        {reviewSummary.opening_name && (
          <div className={styles.summaryMetaRow}>
            <span>{reviewSummary.opening_name}</span>
            {reviewSummary.eco && <span className="mono">{reviewSummary.eco}</span>}
          </div>
        )}
        <table className={styles.summaryTable}>
          <thead>
            <tr>
              <th>Metric</th>
              <th className={styles.numCol}>Me</th>
              <th className={styles.numCol}>Opponent</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Accuracy</td>
              <td className={`mono ${styles.numCol}`}>{fmtPhaseAcc(reviewSummary.me.accuracy)}</td>
              <td className={`mono ${styles.numCol}`}>{fmtPhaseAcc(reviewSummary.opponent.accuracy)}</td>
            </tr>
            {(["opening", "middlegame", "endgame"] as const).map((ph) => (
              <tr key={ph}>
                <td className={styles.muted} style={{ textTransform: "capitalize" }}>{ph}</td>
                <td className={`mono ${styles.numCol}`}>{fmtPhaseAcc(reviewSummary.me.phase_accuracy[ph])}</td>
                <td className={`mono ${styles.numCol}`}>{fmtPhaseAcc(reviewSummary.opponent.phase_accuracy[ph])}</td>
              </tr>
            ))}
            {summaryRows.map((row) => (
              <tr key={row.key}>
                <td style={row.colorVar ? { color: row.colorVar } : undefined}>{row.label}</td>
                <td className={`mono ${styles.numCol}`}>{reviewSummary.me.counts[row.key] ?? 0}</td>
                <td className={`mono ${styles.numCol}`}>{reviewSummary.opponent.counts[row.key] ?? 0}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {reviewSummary.biggest_swings.length > 0 && (
          <div>
            <span className={styles.subSectionLabel}>Biggest eval swings</span>
            <div className={styles.swingList}>
              {reviewSummary.biggest_swings.map((sw) => (
                <button
                  key={sw.ply}
                  type="button"
                  className={styles.swingBtn}
                  onClick={() => {
                    setAutoPlaying(false);
                    setPreview(null);
                    if (exploreMode) exitExploreMode();
                    setSelectedPly(sw.ply);
                  }}
                >
                  <span className="mono">{sw.label}</span>
                  <span className={`mono ${styles.muted}`}>
                    {formatEvalWhite(sw.eval_before_cp, sw.mate_before)} →{" "}
                    {formatEvalWhite(sw.eval_after_cp, sw.mate_after)} ({sw.abs_swing.toFixed(1)}%)
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  };

  const renderPlayerStrip = (color: "white" | "black", player: PlayerInfo, clockMs: number | null) => (
    <div className={styles.playerStrip}>
      <div className={styles.playerIdentity}>
        <span className={color === "white" ? styles.colorSquareWhite : styles.colorSquareBlack} />
        <span className={styles.playerName}>{player.name}</span>
        {player.rating !== null && (
          <span className={`mono ${styles.playerRating}`}>{player.rating}</span>
        )}
      </div>
      <span className={`mono ${styles.clock}`}>{formatClockMs(clockMs)}</span>
    </div>
  );

  if (focusMode) {
    const coachOverride = selectedMove ? coachOverrides[selectedMove.ply] : undefined;
    const focusCoach =
      coachOverride && coachOverride.source === "coach"
        ? coachOverride
        : selectedMove?.coach_explanation;

    return (
      <FocusShell
        containerRef={focusContainerRef}
        ariaLabel="Game Review Focus mode"
        showEscHint={showEscHint}
        headerLeft={
          <div className={styles.focusHeaderMeta}>
            <span>{oppLabel}</span>
            {game.result && (
              <>
                <span className={styles.focusHeaderSep}>·</span>
                <span className="mono">{game.result}</span>
              </>
            )}
            {game.opening_name && (
              <>
                <span className={styles.focusHeaderSep}>·</span>
                <span>{game.opening_name}</span>
              </>
            )}
            {gameDateStr && (
              <>
                <span className={styles.focusHeaderSep}>·</span>
                <span className="mono">{gameDateStr}</span>
              </>
            )}
          </div>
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
        boardTop={renderPlayerStrip(topColor, topPlayer, topClock)}
        board={
          <>
            <EvalBar whiteWinPct={whiteWinPct} evalLabel={evalLabel} orientation={orientation} />
            <div style={{ flex: 1, minWidth: 0, height: "100%" }}>
              <ChessBoardView
                id={`review-focus-board-${game.id}`}
                fen={displayFen}
                orientation={orientation}
                lastMoveUci={lastMoveUci}
                bestMoveArrowUci={bestMoveArrowUci}
                accentColor={bestArrowColor}
                allowDragging={!preview && (exploreMode || hiddenForFindMove)}
                isCapture={Boolean(
                  !preview && !exploreMode && !hiddenForFindMove && selectedMove?.san.includes("x")
                )}
                onPieceDrop={exploreMode ? handleExploreDrop : handleFindMoveDrop}
              />
            </div>
          </>
        }
        boardBottom={renderPlayerStrip(bottomColor, bottomPlayer, bottomClock)}
        controls={
          <>
            <div className={styles.transportGroup}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly(0);
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly === 0}
                aria-label="First position (Home)"
              >
                <StepFirstIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly((p) => Math.max(0, p - 1));
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly === 0}
                aria-label="Previous move (Left arrow)"
              >
                <StepPrevIcon />
              </button>
              <button
                type="button"
                className={autoPlaying ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                disabled={exploreMode || Boolean(preview) || moves.length === 0}
                onClick={() => {
                  if (!autoPlaying && selectedPly >= moves.length) setSelectedPly(0);
                  setAutoPlaying((v) => !v);
                }}
                aria-label="Auto-play (Space)"
              >
                {autoPlaying ? "Pause" : "Play"}
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly((p) => Math.min(moves.length, p + 1));
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly >= moves.length}
                aria-label="Next move (Right arrow)"
              >
                <StepNextIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly(moves.length);
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly >= moves.length}
                aria-label="Final position (End)"
              >
                <StepLastIcon />
              </button>
            </div>

            <div className={styles.autoPlayControls}>
              <select
                aria-label="Auto-play speed"
                className={`select ${styles.speedSelect} mono`}
                value={autoPlaySpeedMs}
                onChange={(e) => setAutoPlaySpeedMs(Number(e.target.value))}
              >
                <option value={500}>0.5 s</option>
                <option value={1000}>1 s</option>
                <option value={2000}>2 s</option>
                <option value={3000}>3 s</option>
              </select>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setFlipped((f) => !f)}
                title="Flip board (F)"
              >
                <FlipIcon />
              </button>
              {preview && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => setPreview(null)}
                >
                  Return to game
                </button>
              )}
              <div className={styles.hintsWrap}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm mono"
                  aria-label="Keyboard shortcuts"
                  onClick={() => setShowHintsPopover((v) => !v)}
                >
                  ?
                </button>
                {showHintsPopover && (
                  <div className={styles.hintsPopover} role="dialog" aria-label="Keyboard shortcuts">
                    <div className={styles.hintRow}><span>Step move</span><span className={styles.hintKey}>← / →</span></div>
                    <div className={styles.hintRow}><span>Start / end</span><span className={styles.hintKey}>Home / End</span></div>
                    <div className={styles.hintRow}><span>Auto-play</span><span className={styles.hintKey}>Space</span></div>
                    <div className={styles.hintRow}><span>Prev / next key</span><span className={styles.hintKey}>P / N</span></div>
                    <div className={styles.hintRow}><span>Flip board</span><span className={styles.hintKey}>F</span></div>
                    <div className={styles.hintRow}><span>Toggle Focus</span><span className={styles.hintKey}>Z</span></div>
                    <div className={styles.hintRow}><span>Exit</span><span className={styles.hintKey}>Esc</span></div>
                  </div>
                )}
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setFocusEnabled(false)}
              >
                Exit
              </button>
            </div>
          </>
        }
        sideTop={
          <div className={styles.focusExplainWrap}>
            <div className={styles.explainTop} style={{ paddingBottom: "6px" }}>
              <h2 className={styles.focusExplainHeading}>
                {hiddenForFindMove && selectedMove ? `Before ${moveTitle}` : moveTitle}
              </h2>
              {!preview && !hiddenForFindMove && selectedMove && (
                <div className={styles.tagRow}>
                  {showHighlights && selectedMove.highlight && (
                    <span
                      className={styles.clsTag}
                      style={{ color: highlightTextColorVar(selectedMove.highlight) }}
                    >
                      <span
                        className={styles.clsDot}
                        style={{ backgroundColor: highlightColorVar(selectedMove.highlight) }}
                      />
                      <span>
                        {selectedMove.highlight} ({highlightMarker(selectedMove.highlight)})
                      </span>
                    </span>
                  )}
                  {selectedMove.classification && (
                    <span
                      className={styles.clsTag}
                      style={{ color: classificationTextColorVar(selectedMove.classification) }}
                    >
                      <span
                        className={styles.clsDot}
                        style={{ backgroundColor: classificationColorVar(selectedMove.classification) }}
                      />
                      <span>{selectedMove.classification}</span>
                    </span>
                  )}
                </div>
              )}
            </div>

            {selectedMove && !hiddenForFindMove && !preview ? (
              <>
                <div className={styles.evalDiffRow}>
                  <span className="mono">
                    {formatEvalWhite(selectedMove.eval_before_cp, selectedMove.mate_before)}
                    {" → "}
                    {formatEvalWhite(selectedMove.eval_after_cp, selectedMove.mate_after)}
                  </span>
                  {selectedMove.best_san && (
                    <span className={styles.muted}>
                      Best: <strong className={styles.prefSan}>{selectedMove.best_san}</strong>
                    </span>
                  )}
                </div>
                <p className={styles.coachText}>
                  {selectedMove.template_text || buildFallbackSentence(selectedMove)}
                </p>
                {focusCoach && (
                  <p className={styles.muted}>{focusCoach.explanation}</p>
                )}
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
                      Try again
                    </button>
                  )}
                </div>
              </>
            ) : hiddenForFindMove && selectedMove ? (
              <div className={styles.findMoveBox}>
                <p className={styles.coachText}>
                  Play a move within 5 win% of best on the board.
                </p>
                {findAttemptNote[selectedMove.ply] && (
                  <p className={`mono ${styles.findFeedback}`}>{findAttemptNote[selectedMove.ply]}</p>
                )}
                <div className={styles.coachActions}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() =>
                      setRevealedPlies((prev) => ({ ...prev, [selectedMove.ply]: true }))
                    }
                  >
                    Reveal best line
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setFindMoveMode(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <p className={styles.muted}>
                {preview
                  ? `Previewing line ${preview.lineIndex + 1} (${preview.evalStr}) · step ${preview.step}/${preview.pvUcis.length}`
                  : "Step through the game with ←/→ or press Space to auto-play."}
              </p>
            )}
          </div>
        }
        sideMiddle={
          <>
            <div className={styles.focusTabBar} role="tablist" aria-label="Review panels">
              {(
                [
                  ["moves", "Moves"],
                  ["keys", "Key moments"],
                  ["lines", "Lines"],
                  ["summary", "Summary"],
                ] as const
              ).map(([tabId, label]) => (
                <button
                  key={tabId}
                  type="button"
                  role="tab"
                  aria-selected={focusTab === tabId}
                  className={
                    focusTab === tabId
                      ? `${styles.focusTab} ${styles.focusTabActive}`
                      : styles.focusTab
                  }
                  onClick={() => setFocusTab(tabId)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className={styles.focusTabBody}>
              {focusTab === "moves" && renderMoveTable(styles.focusMoveListScroll)}
              {focusTab === "keys" && renderKeyMomentsContent()}
              {focusTab === "lines" && renderEngineLinesContent()}
              {focusTab === "summary" && renderSummaryTableContent()}
            </div>
          </>
        }
        sideBottom={
          <>
            <div className={styles.focusGraphHeader}>
              <span className="section-label">
                {focusGraphMode === "eval" ? "Evaluation" : "Clock"}
              </span>
              <div className={styles.chipRow}>
                <button
                  type="button"
                  className={
                    focusGraphMode === "eval"
                      ? `${styles.chipTab} ${styles.chipTabActive}`
                      : styles.chipTab
                  }
                  onClick={() => setFocusGraphMode("eval")}
                >
                  Eval
                </button>
                {game.clock_summary.has_clock_data && (
                  <button
                    type="button"
                    className={
                      focusGraphMode === "clock"
                        ? `${styles.chipTab} ${styles.chipTabActive}`
                        : styles.chipTab
                    }
                    onClick={() => setFocusGraphMode("clock")}
                  >
                    Clock
                  </button>
                )}
              </div>
            </div>
            {focusGraphMode === "eval" || !game.clock_summary.has_clock_data ? (
              <EvalGraph
                moves={moves}
                myColor={game.my_color}
                selectedPly={selectedPly}
                keyMoments={allKeyMoments}
                showHighlights={showHighlights}
                height={116}
                compact
                onSelectPly={(ply) => {
                  setAutoPlaying(false);
                  setPreview(null);
                  if (exploreMode) exitExploreMode();
                  setSelectedPly(ply);
                }}
              />
            ) : (
              <ClockGraph
                clockSummary={game.clock_summary}
                totalPlies={moves.length}
                selectedPly={selectedPly}
                height={116}
                compact
                onSelectPly={(ply) => {
                  setAutoPlaying(false);
                  setPreview(null);
                  if (exploreMode) exitExploreMode();
                  setSelectedPly(ply);
                }}
              />
            )}
          </>
        }
      />
    );
  }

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
              setAutoPlaying(false);
              setPreview(null);
              if (exploreMode) exitExploreMode();
              setFindMoveMode((v) => !v);
            }}
          >
            Try again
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
            onClick={() => setFocusEnabled(true)}
            title="Enter Focus mode (Z)"
          >
            Focus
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
                allowDragging={!preview && (exploreMode || hiddenForFindMove)}
                isCapture={Boolean(
                  !preview && !exploreMode && !hiddenForFindMove && selectedMove?.san.includes("x")
                )}
                onPieceDrop={exploreMode ? handleExploreDrop : handleFindMoveDrop}
              />
            </div>
          </div>

          {preview && (
            <div className={styles.previewBanner} aria-live="polite">
              <span>
                Previewing line {preview.lineIndex + 1} ({preview.evalStr}) · move{" "}
                <span className="mono">
                  {preview.step}/{preview.pvUcis.length}
                </span>
                {preview.step > 0 && preview.sanMoves[preview.step - 1]
                  ? ` (${preview.sanMoves[preview.step - 1]})`
                  : ""}
              </span>
              <div className={styles.keyNavGroup}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={preview.step <= 0}
                  onClick={() =>
                    setPreview((p) => (p ? { ...p, step: Math.max(0, p.step - 1) } : null))
                  }
                  aria-label="Previous preview move"
                >
                  <StepPrevIcon />
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={preview.step >= preview.pvUcis.length}
                  onClick={() =>
                    setPreview((p) =>
                      p ? { ...p, step: Math.min(p.pvUcis.length, p.step + 1) } : null
                    )
                  }
                  aria-label="Next preview move"
                >
                  <StepNextIcon />
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => setPreview(null)}
                >
                  Return to game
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
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly(0);
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly === 0}
                aria-label="First position (Home)"
              >
                <StepFirstIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly((p) => Math.max(0, p - 1));
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly === 0}
                aria-label="Previous move (Left arrow)"
              >
                <StepPrevIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly((p) => Math.min(moves.length, p + 1));
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly >= moves.length}
                aria-label="Next move (Right arrow)"
              >
                <StepNextIcon />
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setAutoPlaying(false);
                  setSelectedPly(moves.length);
                }}
                disabled={exploreMode || Boolean(preview) || selectedPly >= moves.length}
                aria-label="Final position (End)"
              >
                <StepLastIcon />
              </button>
            </div>
            <div className={styles.keyNavGroup}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={exploreMode || Boolean(preview) || !hasPrevKey}
                onClick={jumpPrevKeyMoment}
                title="Previous key moment (P)"
              >
                Prev key
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={exploreMode || Boolean(preview) || !hasNextKey}
                onClick={jumpNextKeyMoment}
                title="Next key moment (N)"
              >
                Next key
              </button>
            </div>
            <span className={`mono ${styles.plyCounter}`}>
              {preview
                ? `Preview ${preview.step}/${preview.pvUcis.length}`
                : exploreMode
                  ? `Explore · ${exploreMovesSan.length} moves`
                  : `Ply ${selectedPly} / ${moves.length}`}
            </span>
          </div>

          <div className={styles.autoPlayRow}>
            <div className={styles.autoPlayControls}>
              <button
                type="button"
                className={autoPlaying ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                disabled={exploreMode || Boolean(preview) || moves.length === 0}
                onClick={() => {
                  if (!autoPlaying && selectedPly >= moves.length) {
                    setSelectedPly(0);
                  }
                  setAutoPlaying((v) => !v);
                }}
                title="Auto-play (Space)"
              >
                {autoPlaying ? "Pause" : "Auto-play"}
              </button>
              <select
                aria-label="Auto-play speed"
                className={`select ${styles.speedSelect} mono`}
                value={autoPlaySpeedMs}
                onChange={(e) => setAutoPlaySpeedMs(Number(e.target.value))}
              >
                <option value={500}>0.5 s</option>
                <option value={1000}>1 s</option>
                <option value={2000}>2 s</option>
                <option value={3000}>3 s</option>
              </select>
              <label className={styles.inlineCheck}>
                <input
                  type="checkbox"
                  checked={pauseAtKeyMoments}
                  onChange={(e) => setPauseAtKeyMoments(e.target.checked)}
                />
                <span>Pause at key moments</span>
              </label>
            </div>
            <span className={`mono ${styles.shortcutHint}`}>
              Space play · P/N key · ←/→ step
            </span>
          </div>

          <EvalGraph
            moves={moves}
            myColor={game.my_color}
            selectedPly={selectedPly}
            keyMoments={allKeyMoments}
            showHighlights={showHighlights}
            onSelectPly={(ply) => {
              setAutoPlaying(false);
              setPreview(null);
              if (exploreMode) exitExploreMode();
              setSelectedPly(ply);
            }}
          />

          <ClockGraph
            clockSummary={game.clock_summary}
            totalPlies={moves.length}
            selectedPly={selectedPly}
            onSelectPly={(ply) => {
              setAutoPlaying(false);
              setPreview(null);
              if (exploreMode) exitExploreMode();
              setSelectedPly(ply);
            }}
          />
        </div>

        <aside className={styles.sideColumn}>
          {reviewSummary && isAnalyzed && (
            <div className={`panel ${styles.summaryPanel} bp-fade-in`}>
              <div className={styles.panelHeader}>
                <span className="section-label">Review summary</span>
                {reviewSummary.book_ended_ply !== null && (
                  <span className={`mono ${styles.muted}`}>
                    Book through ply {reviewSummary.book_ended_ply}
                  </span>
                )}
              </div>
              <div className={styles.summaryBody}>
                {reviewSummary.opening_name && (
                  <div className={styles.summaryMetaRow}>
                    <span>{reviewSummary.opening_name}</span>
                    {reviewSummary.eco && <span className="mono">{reviewSummary.eco}</span>}
                  </div>
                )}

                <table className={styles.summaryTable}>
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th className={styles.numCol}>Me</th>
                      <th className={styles.numCol}>Opponent</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Accuracy</td>
                      <td className={`mono ${styles.numCol}`}>
                        {fmtPhaseAcc(reviewSummary.me.accuracy)}
                      </td>
                      <td className={`mono ${styles.numCol}`}>
                        {fmtPhaseAcc(reviewSummary.opponent.accuracy)}
                      </td>
                    </tr>
                    {(["opening", "middlegame", "endgame"] as const).map((ph) => (
                      <tr key={ph}>
                        <td className={styles.muted} style={{ textTransform: "capitalize" }}>
                          {ph}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {fmtPhaseAcc(reviewSummary.me.phase_accuracy[ph])}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {fmtPhaseAcc(reviewSummary.opponent.phase_accuracy[ph])}
                        </td>
                      </tr>
                    ))}
                    {summaryRows.map((row) => (
                      <tr key={row.key}>
                        <td style={row.colorVar ? { color: row.colorVar } : undefined}>
                          {row.label}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {reviewSummary.me.counts[row.key] ?? 0}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {reviewSummary.opponent.counts[row.key] ?? 0}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                {reviewSummary.biggest_swings.length > 0 && (
                  <div>
                    <span className={styles.subSectionLabel}>Biggest eval swings</span>
                    <div className={styles.swingList}>
                      {reviewSummary.biggest_swings.map((sw) => (
                        <button
                          key={sw.ply}
                          type="button"
                          className={styles.swingBtn}
                          onClick={() => {
                            setAutoPlaying(false);
                            setPreview(null);
                            if (exploreMode) exitExploreMode();
                            setSelectedPly(sw.ply);
                          }}
                        >
                          <span className="mono">{sw.label}</span>
                          <span className={`mono ${styles.muted}`}>
                            {formatEvalWhite(sw.eval_before_cp, sw.mate_before)} →{" "}
                            {formatEvalWhite(sw.eval_after_cp, sw.mate_after)} (
                            {sw.abs_swing.toFixed(1)}%)
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {game.game_summary ? (
            <div className={`panel ${styles.summaryPanel} bp-slide-up`}>
              <div className={styles.panelHeader}>
                <span className="section-label">Coach summary</span>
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

          {isAnalyzed && allKeyMoments.length > 0 && (
            <div className={`panel ${styles.summaryPanel}`}>
              <div className={styles.panelHeader}>
                <span className="section-label">Key moments</span>
                <div className={styles.chipRow} role="tablist" aria-label="Filter key moments">
                  {(["all", "mine", "opponent"] as const).map((tab) => (
                    <button
                      key={tab}
                      type="button"
                      role="tab"
                      aria-selected={keyFilter === tab}
                      className={
                        keyFilter === tab
                          ? `${styles.chipTab} ${styles.chipTabActive}`
                          : styles.chipTab
                      }
                      onClick={() => setKeyFilter(tab)}
                    >
                      {tab === "all" ? "All" : tab === "mine" ? "Mine" : "Opponent"}
                    </button>
                  ))}
                </div>
              </div>
              {filteredKeyMoments.length === 0 ? (
                <div className={styles.summaryBody}>
                  <p className={styles.muted}>No key moments match this filter.</p>
                </div>
              ) : (
                <div className={styles.keyMomentList}>
                  {filteredKeyMoments.map((km) => (
                    <button
                      key={km.ply}
                      type="button"
                      className={
                        km.ply === selectedPly && !exploreMode
                          ? `${styles.keyMomentBtn} ${styles.keyMomentBtnActive}`
                          : styles.keyMomentBtn
                      }
                      onClick={() => {
                        setAutoPlaying(false);
                        setPreview(null);
                        if (exploreMode) exitExploreMode();
                        setSelectedPly(km.ply);
                      }}
                    >
                      <span className="mono">{km.label}</span>
                      <span className={styles.keyMomentReason}>
                        {formatKeyMomentReason(km.reasons)} · {km.abs_swing.toFixed(0)}%
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className={`panel ${styles.moveListPanel}`}>
            <div className={styles.panelHeader}>
              <span className="section-label">Moves</span>
              <span className={`mono ${styles.muted}`}>{moves.length} plies</span>
            </div>
            <div ref={moveListScrollRef} className={styles.moveListScroll}>
              <table className={styles.moveTable}>
                <tbody>
                  {moveRows.map((row) => (
                    <tr key={row.moveNum}>
                      <td className={`mono ${styles.moveNumCell}`}>{row.moveNum}.</td>
                      {[row.white, row.black].map((mv, idx) => {
                        if (!mv) {
                          return <td key={idx} className={styles.moveCell} />;
                        }
                        const isSelected = !exploreMode && !preview && mv.ply === selectedPly;
                        const hlMarker = showHighlights ? highlightMarker(mv.highlight) : "";
                        const marker = classificationMarker(mv.classification);
                        const showQuietMarker =
                          !hlMarker && (marker === "?!" || marker === "?" || marker === "??");
                        const isBook = !hlMarker && marker === "book";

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
                                setAutoPlaying(false);
                                setPreview(null);
                                if (exploreMode) exitExploreMode();
                                setSelectedPly(mv.ply);
                              }}
                            >
                              <span className={styles.sanText}>{mv.san}</span>
                              {hlMarker && (
                                <span
                                  className={`mono ${styles.moveMarker}`}
                                  style={{
                                    color: highlightTextColorVar(mv.highlight),
                                  }}
                                >
                                  {hlMarker}
                                </span>
                              )}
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
              {!exploreMode && !preview && !hiddenForFindMove && (
                <div className={styles.tagRow}>
                  {showHighlights && selectedMove?.highlight && (
                    <span
                      className={`${styles.clsTag} ${styles.highlightRow}`}
                      style={{ color: highlightTextColorVar(selectedMove.highlight) }}
                    >
                      <span
                        className={styles.clsDot}
                        style={{ backgroundColor: highlightColorVar(selectedMove.highlight) }}
                      />
                      <span>
                        {selectedMove.highlight} ({highlightMarker(selectedMove.highlight)})
                      </span>
                    </span>
                  )}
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
                  Drag pieces on the board to test legal variations. Click any line below to preview it.
                </p>
                {exploreMovesSan.length > 0 && (
                  <p className={`mono ${styles.pvLine} bp-fade-in`}>
                    Line: {exploreMovesSan.join(" ")}
                  </p>
                )}
                {exploreLoading ? (
                  <p className={`${styles.muted} ${styles.inlineStatus}`}>
                    <SpinnerIcon size={12} />
                    <span>Evaluating top 3 lines (depth {EXPLORE_EVAL_DEPTH})...</span>
                  </p>
                ) : exploreError ? (
                  <p className={styles.errorText}>{exploreError}</p>
                ) : exploreLines.length > 0 ? (
                  <div className={styles.engineLinesBox} aria-label="Explore top engine lines">
                    {exploreLines.map((ln, idx) => {
                      const pvMoves = ln.pv?.length ? ln.pv : ln.move_uci ? [ln.move_uci] : [];
                      const sanLine = uciLineToSan(exploreFen, pvMoves, 6);
                      const isActive = preview?.fromExplore && preview.lineIndex === idx;
                      return (
                        <button
                          key={`${ln.move_uci}-${idx}`}
                          type="button"
                          className={
                            isActive
                              ? `${styles.engineLineBtn} ${styles.engineLineBtnActive}`
                              : styles.engineLineBtn
                          }
                          onClick={() => enterLinePreview(exploreFen, ln, idx, true)}
                        >
                          <span className={styles.engineLineEval}>
                            {formatEvalWhite(ln.cp, ln.mate)}
                          </span>
                          <span className={styles.engineLineSan}>{sanLine || ln.move_uci}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : null}
                <div className={styles.coachActions}>
                  {preview && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => setPreview(null)}
                    >
                      Return to explore
                    </button>
                  )}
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
                Select a move from the table or press Space to auto-play through the game.
              </p>
            ) : hiddenForFindMove ? (
              <div className={`${styles.findMoveBox} bp-fade-in`}>
                <span className="section-label">Try again</span>
                <p className={styles.explainBody}>
                  The board is reset before {selectedMove.color}'s move on move{" "}
                  {Math.ceil(selectedMove.ply / 2)}. Play a move within 5 win% of Stockfish's best choice.
                </p>
                {gradingTryAgain && (
                  <p className={`${styles.muted} ${styles.inlineStatus}`}>
                    <SpinnerIcon size={12} />
                    <span>Checking candidate move...</span>
                  </p>
                )}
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
                    Reveal best line
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setFindMoveMode(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <div className={styles.explainDetails}>
                {findAttemptNote[selectedMove.ply] && (
                  <p className={`mono ${findSolvedPlies[selectedMove.ply] ? styles.findSolvedNote : styles.findFeedback}`}>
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

                {topLines.length > 0 && (
                  <div className={styles.field}>
                    <span className="section-label">
                      Engine lines (click to preview)
                    </span>
                    <div className={styles.engineLinesBox}>
                      {topLines.map((ln, idx) => {
                        const pvMoves = ln.pv?.length ? ln.pv : ln.move_uci ? [ln.move_uci] : [];
                        const sanLine = uciLineToSan(selectedMove.fen_before, pvMoves, 6);
                        const isActive = Boolean(preview && !preview.fromExplore && preview.lineIndex === idx);
                        return (
                          <button
                            key={`${ln.move_uci}-${idx}`}
                            type="button"
                            className={
                              isActive
                                ? `${styles.engineLineBtn} ${styles.engineLineBtnActive}`
                                : styles.engineLineBtn
                            }
                            onClick={() => enterLinePreview(selectedMove.fen_before, ln, idx, false)}
                          >
                            <span className={styles.engineLineEval}>
                              {formatEvalWhite(ln.cp, ln.mate)}
                            </span>
                            <span className={styles.engineLineSan}>{sanLine || ln.move_uci}</span>
                          </button>
                        );
                      })}
                    </div>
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
                              Try again
                            </button>
                          )}
                          {findSolvedPlies[selectedMove.ply] && selectedPly < moves.length && (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => {
                                setFindMoveMode(false);
                                setSelectedPly((p) => Math.min(moves.length, p + 1));
                              }}
                            >
                              Continue game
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
