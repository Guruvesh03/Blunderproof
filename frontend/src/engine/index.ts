import { api, type AnalysisUploadResponse, type EvalLine, type EvalResponse } from "../lib/api";

export type EngineMode = "native" | "browser";

export const ENGINE_MODE: EngineMode =
  String(import.meta.env.VITE_ENGINE_MODE || "").trim().toLowerCase() === "browser"
    ? "browser"
    : "native";

export const BROWSER_GAME_DEPTH = 10;
export const BROWSER_SINGLE_DEPTH = 12;

export async function evaluatePositionUnified(
  fen: string,
  depth?: number,
  multipv = 3,
  signal?: AbortSignal
): Promise<EvalResponse> {
  if (ENGINE_MODE === "browser") {
    const { wasmEngine } = await import("./wasmEngine");
    return wasmEngine.evaluate(fen, depth ?? BROWSER_SINGLE_DEPTH, multipv, signal);
  }
  return api.evaluatePosition(fen, depth, multipv, signal);
}

export async function analyzeGameInBrowser(
  gameId: number,
  onProgress?: (completed: number, total: number) => void,
  depth = BROWSER_GAME_DEPTH,
  multipv = 3
): Promise<AnalysisUploadResponse> {
  const game = await api.getGame(gameId);
  const moves = [...game.moves].sort((a, b) => a.ply - b.ply);
  if (!moves.length) {
    return api.uploadGameAnalysis(gameId, depth, []);
  }

  const { wasmEngine } = await import("./wasmEngine");
  const orderedFens = [moves[0].fen_before, ...moves.map((m) => m.fen_after)];
  const uniqueFens = Array.from(new Set(orderedFens));
  const collected: Array<{ fen: string; lines: EvalLine[] }> = [];

  for (let i = 0; i < uniqueFens.length; i += 1) {
    const fen = uniqueFens[i];
    const res = await wasmEngine.evaluate(fen, depth, multipv);
    collected.push({ fen, lines: res.lines });
    onProgress?.(i + 1, uniqueFens.length);
  }

  return api.uploadGameAnalysis(gameId, depth, collected);
}
