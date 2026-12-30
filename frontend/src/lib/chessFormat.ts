import { Chess } from "chess.js";
import type { EvalLine, MoveClassification, MoveRecord } from "./api";

export function formatClockMs(ms: number | null): string {
  if (ms === null || ms === undefined) return "—";
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(seconds).padStart(2, "0");
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function formatEvalWhite(cp: number | null, mate: number | null): string {
  if (mate !== null && mate !== undefined) {
    if (mate === 0) return "#";
    return mate > 0 ? `#${mate}` : `-#${Math.abs(mate)}`;
  }
  if (cp !== null && cp !== undefined) {
    const val = (cp / 100).toFixed(2);
    return cp > 0 ? `+${val}` : val;
  }
  return "—";
}

export function whiteWinPctAfterMove(move: MoveRecord): number {
  if (move.win_pct_after === null || move.win_pct_after === undefined) {
    return 50;
  }
  return move.color === "white" ? move.win_pct_after : 100 - move.win_pct_after;
}

export function parseTopEvalLines(bestLineJson: string | null): EvalLine[] {
  if (!bestLineJson) return [];
  try {
    const parsed = JSON.parse(bestLineJson) as EvalLine[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function uciLineToSan(fenBefore: string, uciMoves: string[], maxMoves = 5): string {
  if (!uciMoves.length) return "";
  try {
    const chess = new Chess(fenBefore);
    const sanList: string[] = [];
    for (const uci of uciMoves.slice(0, maxMoves)) {
      if (uci.length < 4) break;
      const from = uci.slice(0, 2);
      const to = uci.slice(2, 4);
      const promotion = uci.length > 4 ? uci[4] : undefined;
      const move = chess.move({ from, to, promotion });
      if (!move) break;
      sanList.push(move.san);
    }
    return sanList.join(" ");
  } catch {
    return uciMoves.slice(0, maxMoves).join(" ");
  }
}

export function classificationColorVar(cls: MoveClassification | null): string {
  switch (cls) {
    case "best":
      return "var(--cls-best)";
    case "excellent":
      return "var(--cls-excellent)";
    case "good":
      return "var(--cls-good)";
    case "book":
      return "var(--cls-book)";
    case "inaccuracy":
      return "var(--cls-inaccuracy)";
    case "mistake":
      return "var(--cls-mistake)";
    case "blunder":
      return "var(--cls-blunder)";
    default:
      return "var(--ink-muted)";
  }
}

export function classificationTextColorVar(cls: MoveClassification | null): string {
  switch (cls) {
    case "best":
      return "var(--class-best-text)";
    case "excellent":
      return "var(--class-excellent-text)";
    case "good":
      return "var(--class-good-text)";
    case "book":
      return "var(--class-book-text)";
    case "inaccuracy":
      return "var(--class-inaccuracy-text)";
    case "mistake":
      return "var(--class-mistake-text)";
    case "blunder":
      return "var(--class-blunder-text)";
    default:
      return "var(--ink-muted)";
  }
}

export function classificationMarker(cls: MoveClassification | null): string {
  switch (cls) {
    case "inaccuracy":
      return "?!";
    case "mistake":
      return "?";
    case "blunder":
      return "??";
    case "book":
      return "book";
    default:
      return "";
  }
}

export function isInaccuracyOrWorse(cls: MoveClassification | null): boolean {
  return cls === "inaccuracy" || cls === "mistake" || cls === "blunder";
}

export function highlightMarker(highlight: "great" | "brilliant" | null | undefined): string {
  if (highlight === "brilliant") return "!!";
  if (highlight === "great") return "!";
  return "";
}

export function highlightColorVar(highlight: "great" | "brilliant" | null | undefined): string {
  if (highlight === "brilliant") return "var(--cls-brilliant)";
  if (highlight === "great") return "var(--cls-great)";
  return "var(--ink-muted)";
}

export function highlightTextColorVar(highlight: "great" | "brilliant" | null | undefined): string {
  if (highlight === "brilliant") return "var(--class-brilliant-text)";
  if (highlight === "great") return "var(--class-great-text)";
  return "var(--ink-muted)";
}

export function buildFallbackSentence(move: MoveRecord): string {
  const bestSan = move.best_san;
  const evalAfter = formatEvalWhite(move.eval_after_cp, move.mate_after);
  const evalBefore = formatEvalWhite(move.eval_before_cp, move.mate_before);

  if (move.classification === "book" || move.is_book) {
    return `${move.san} is a recognized book move.`;
  }
  if (!bestSan || move.uci === move.best_uci) {
    return `You played ${move.san}, matching Stockfish's top choice (${evalAfter}).`;
  }
  if (move.missed_win) {
    return `You played ${move.san} (${evalAfter}), missing a winning continuation with ${bestSan} (${evalBefore}).`;
  }
  if (isInaccuracyOrWorse(move.classification)) {
    return `You played ${move.san} (${evalAfter}). Stockfish prefers ${bestSan} (${evalBefore}).`;
  }
  return `You played ${move.san} (${evalAfter}). Top engine choice was ${bestSan} (${evalBefore}).`;
}
