/**
 * Browser Stockfish WebAssembly runner inside a dedicated Web Worker.
 * Note: Stockfish WASM is licensed under GPLv3 (see /stockfish/Copying.txt and docs/DEPLOY.md).
 */

import { Chess } from "chess.js";
import type { EvalLine, EvalResponse } from "../lib/api";

const WASM_WORKER_URL = "/stockfish/stockfish-19-lite-single.js";
const CONSERVATIVE_HASH_MB = 32;

function parseUciInfoLine(line: string, blackTurn: boolean): { multipv: number; data: EvalLine } | null {
  if (!line.startsWith("info ") || !line.includes(" score ")) {
    return null;
  }

  const tokens = line.trim().split(/\s+/);
  let multipv = 1;
  let cp: number | null = null;
  let mate: number | null = null;
  let pv: string[] = [];

  for (let i = 1; i < tokens.length; i += 1) {
    const tok = tokens[i];
    if (tok === "multipv" && i + 1 < tokens.length) {
      multipv = Math.max(1, Number(tokens[i + 1]) || 1);
      i += 1;
    } else if (tok === "score" && i + 2 < tokens.length) {
      const kind = tokens[i + 1];
      const rawVal = Number(tokens[i + 2]);
      if (Number.isFinite(rawVal)) {
        const signed = blackTurn ? -rawVal : rawVal;
        if (kind === "cp") {
          cp = signed;
          mate = null;
        } else if (kind === "mate") {
          mate = signed;
          cp = null;
        }
      }
      i += 2;
    } else if (tok === "pv") {
      pv = tokens.slice(i + 1).filter((m) => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(m));
      break;
    }
  }

  if (cp === null && mate === null && pv.length === 0) {
    return null;
  }

  return {
    multipv,
    data: {
      move_uci: pv[0] ?? "",
      cp,
      mate,
      pv,
    },
  };
}

class StockfishWasmEngine {
  private worker: Worker | null = null;
  private readyPromise: Promise<void> | null = null;
  private lastMultiPv = 0;
  private queue: Promise<void> = Promise.resolve();

  private ensureWorkerReady(): Promise<void> {
    if (this.readyPromise) return this.readyPromise;

    this.readyPromise = new Promise<void>((resolve, reject) => {
      try {
        const worker = new Worker(WASM_WORKER_URL);
        this.worker = worker;

        let uciOk = false;
        const onInitMsg = (ev: MessageEvent<unknown>) => {
          const text = String(ev.data ?? "");
          for (const rawLine of text.split(/\r?\n/)) {
            const line = rawLine.trim();
            if (!uciOk && line === "uciok") {
              uciOk = true;
              worker.postMessage(`setoption name Hash value ${CONSERVATIVE_HASH_MB}`);
              worker.postMessage("setoption name Threads value 1");
              worker.postMessage("isready");
            } else if (uciOk && line === "readyok") {
              worker.removeEventListener("message", onInitMsg);
              resolve();
              return;
            }
          }
        };

        worker.addEventListener("message", onInitMsg);
        worker.addEventListener("error", (err) => {
          worker.removeEventListener("message", onInitMsg);
          this.worker = null;
          this.readyPromise = null;
          reject(new Error(`Stockfish WASM worker failed: ${err.message}`));
        });

        worker.postMessage("uci");
      } catch (err) {
        this.readyPromise = null;
        reject(err instanceof Error ? err : new Error("Unable to initialize Stockfish WASM worker."));
      }
    });

    return this.readyPromise;
  }

  evaluate(
    fen: string,
    depth = 10,
    multipv = 3,
    signal?: AbortSignal
  ): Promise<EvalResponse> {
    const run = this.queue.then(() => this.evaluateSequential(fen, depth, multipv, signal));
    this.queue = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  private async evaluateSequential(
    fen: string,
    depth: number,
    multipv: number,
    signal?: AbortSignal
  ): Promise<EvalResponse> {
    if (signal?.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }

    const board = new Chess(fen);
    if (board.isCheckmate()) {
      return {
        fen,
        depth,
        lines: [{ move_uci: "", cp: null, mate: 0, pv: [] }],
      };
    }
    if (board.isGameOver()) {
      return {
        fen,
        depth,
        lines: [{ move_uci: "", cp: 0, mate: null, pv: [] }],
      };
    }

    const legalCount = board.moves().length;
    const boundedMultiPv = Math.max(1, Math.min(multipv, legalCount));
    const boundedDepth = Math.max(4, Math.min(14, depth));
    const blackTurn = board.turn() === "b";

    await this.ensureWorkerReady();
    const worker = this.worker;
    if (!worker) {
      throw new Error("Stockfish WASM worker is not available.");
    }

    return new Promise<EvalResponse>((resolve, reject) => {
      const pvMap = new Map<number, EvalLine>();
      let settled = false;

      const cleanup = () => {
        worker.removeEventListener("message", onMessage);
        signal?.removeEventListener("abort", onAbort);
      };

      const onAbort = () => {
        if (settled) return;
        settled = true;
        worker.postMessage("stop");
        cleanup();
        reject(new DOMException("Aborted", "AbortError"));
      };

      const onMessage = (ev: MessageEvent<unknown>) => {
        const text = String(ev.data ?? "");
        for (const rawLine of text.split(/\r?\n/)) {
          const line = rawLine.trim();
          if (!line) continue;
          const parsed = parseUciInfoLine(line, blackTurn);
          if (parsed) {
            pvMap.set(parsed.multipv, parsed.data);
            continue;
          }
          if (line.startsWith("bestmove")) {
            if (settled) return;
            settled = true;
            cleanup();
            const bestToken = line.split(/\s+/)[1];
            const lines = Array.from(pvMap.entries())
              .sort((a, b) => a[0] - b[0])
              .map(([, entry]) => entry)
              .slice(0, boundedMultiPv);
            if (!lines.length && bestToken && bestToken !== "(none)") {
              lines.push({ move_uci: bestToken, cp: 0, mate: null, pv: [bestToken] });
            }
            resolve({ fen, depth: boundedDepth, lines });
            return;
          }
        }
      };

      signal?.addEventListener("abort", onAbort, { once: true });
      worker.addEventListener("message", onMessage);

      if (this.lastMultiPv !== boundedMultiPv) {
        worker.postMessage(`setoption name MultiPV value ${boundedMultiPv}`);
        this.lastMultiPv = boundedMultiPv;
      }
      worker.postMessage(`position fen ${fen}`);
      worker.postMessage(`go depth ${boundedDepth}`);
    });
  }
}

export const wasmEngine = new StockfishWasmEngine();
