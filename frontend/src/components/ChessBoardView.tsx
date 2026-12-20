import { useEffect, useMemo, useRef, useState } from "react";
import { Chess, type Square } from "chess.js";
import {
  Chessboard,
  type Arrow,
  type PieceDropHandlerArgs,
  type PieceHandlerArgs,
  type SquareHandlerArgs,
} from "react-chessboard";
import { useReducedMotion } from "../lib/motion";
import { resolveCssColor } from "../lib/theme";
import styles from "./ChessBoardView.module.css";
import { ACTIVE_PIECE_SET } from "./PieceSet";

interface ChessBoardViewProps {
  id?: string;
  fen: string;
  orientation: "white" | "black";
  lastMoveUci: string | null;
  selectedSquare?: string | null;
  highlightSquares?: string[];
  bestMoveArrowUci: string | null;
  accentColor?: string;
  allowDragging?: boolean;
  isCapture?: boolean;
  onPieceDrop?: (args: PieceDropHandlerArgs) => boolean;
}

export function ChessBoardView({
  id = "review-board",
  fen,
  orientation,
  lastMoveUci,
  selectedSquare = null,
  highlightSquares,
  bestMoveArrowUci,
  accentColor,
  allowDragging = false,
  isCapture = false,
  onPieceDrop,
}: ChessBoardViewProps) {
  const reducedMotion = useReducedMotion();
  const [internalSelected, setInternalSelected] = useState<string | null>(null);
  const [isFlipping, setIsFlipping] = useState(false);
  const prevOrientationRef = useRef<"white" | "black">(orientation);

  // Clear square selection whenever position or interactivity changes.
  useEffect(() => {
    setInternalSelected(null);
  }, [fen, allowDragging]);

  // Subtle board orientation transition without remounting Chessboard.
  useEffect(() => {
    if (prevOrientationRef.current !== orientation) {
      prevOrientationRef.current = orientation;
      if (!reducedMotion) {
        setIsFlipping(true);
        const timer = window.setTimeout(() => setIsFlipping(false), 190);
        return () => window.clearTimeout(timer);
      }
    }
    return undefined;
  }, [orientation, reducedMotion]);

  const activeSelected = selectedSquare ?? internalSelected;

  const boardMeta = useMemo(() => {
    try {
      const chess = new Chess(fen);
      let checkedKingSquare: string | null = null;
      if (chess.inCheck()) {
        const turn = chess.turn();
        const grid = chess.board();
        for (let r = 0; r < 8; r += 1) {
          for (let c = 0; c < 8; c += 1) {
            const cell = grid[r][c];
            if (cell && cell.type === "k" && cell.color === turn) {
              checkedKingSquare = cell.square;
              break;
            }
          }
          if (checkedKingSquare) break;
        }
      }

      const legalMoves = new Map<string, boolean>();
      if (allowDragging && activeSelected) {
        const verbose = chess.moves({
          square: activeSelected as Square,
          verbose: true,
        });
        for (const mv of verbose) {
          legalMoves.set(mv.to, Boolean(mv.captured));
        }
      }

      return { turn: chess.turn(), checkedKingSquare, legalMoves };
    } catch {
      return {
        turn: "w" as const,
        checkedKingSquare: null,
        legalMoves: new Map<string, boolean>(),
      };
    }
  }, [fen, allowDragging, activeSelected]);

  const squareStyles: Record<string, React.CSSProperties> = {};
  if (lastMoveUci && lastMoveUci.length >= 4) {
    const from = lastMoveUci.slice(0, 2);
    const to = lastMoveUci.slice(2, 4);
    squareStyles[from] = { backgroundColor: "var(--board-highlight)" };
    squareStyles[to] = isCapture
      ? {
          backgroundColor: "var(--board-highlight)",
          boxShadow: "inset 0 0 0 2px var(--cls-mistake)",
        }
      : { backgroundColor: "var(--board-highlight)" };
  }

  if (boardMeta.checkedKingSquare) {
    const existing = squareStyles[boardMeta.checkedKingSquare] ?? {};
    squareStyles[boardMeta.checkedKingSquare] = {
      ...existing,
      boxShadow: "inset 0 0 0 3px var(--cls-blunder)",
    };
  }

  if (highlightSquares && highlightSquares.length > 0) {
    for (const sq of highlightSquares) {
      if (sq && sq.length === 2) {
        const existing = squareStyles[sq] ?? {};
        squareStyles[sq] = {
          ...existing,
          boxShadow: "inset 0 0 0 2px var(--cls-mistake)",
        };
      }
    }
  }

  if (activeSelected) {
    squareStyles[activeSelected] = {
      ...(squareStyles[activeSelected] ?? {}),
      backgroundColor: "var(--board-highlight)",
      boxShadow: "inset 0 0 0 2px var(--accent)",
    };
  }

  if (allowDragging && boardMeta.legalMoves.size > 0) {
    boardMeta.legalMoves.forEach((isLegalCapture, targetSq) => {
      const existing = squareStyles[targetSq] ?? {};
      squareStyles[targetSq] = {
        ...existing,
        backgroundImage: isLegalCapture
          ? "radial-gradient(circle, transparent 58%, var(--board-legal-dot) 60%, var(--board-legal-dot) 76%, transparent 78%)"
          : "radial-gradient(circle, var(--board-legal-dot) 21%, transparent 23%)",
      };
    });
  }

  function handleSquareClick({ piece, square }: SquareHandlerArgs) {
    if (!allowDragging || !onPieceDrop) return;

    if (internalSelected && boardMeta.legalMoves.has(square)) {
      const accepted = onPieceDrop({
        piece: {
          isSparePiece: false,
          position: internalSelected,
          pieceType: piece?.pieceType ?? "",
        },
        sourceSquare: internalSelected,
        targetSquare: square,
      });
      setInternalSelected(null);
      if (accepted) return;
    }

    if (internalSelected === square) {
      setInternalSelected(null);
      return;
    }

    if (piece && piece.pieceType.startsWith(boardMeta.turn)) {
      setInternalSelected(square);
    } else {
      setInternalSelected(null);
    }
  }

  function handlePieceDrag({ square }: PieceHandlerArgs) {
    if (!allowDragging || !square) return;
    setInternalSelected(square);
  }

  function handlePieceDragCancel() {
    setInternalSelected(null);
  }

  const arrowColor = accentColor || resolveCssColor("--cls-best") || "var(--cls-best)";
  const arrows: Arrow[] = [];
  if (bestMoveArrowUci && bestMoveArrowUci.length >= 4) {
    arrows.push({
      startSquare: bestMoveArrowUci.slice(0, 2),
      endSquare: bestMoveArrowUci.slice(2, 4),
      color: arrowColor,
    });
  }

  return (
    <div className={isFlipping ? `${styles.boardWrap} ${styles.boardFlipping}` : styles.boardWrap}>
      <Chessboard
        options={{
          id,
          pieces: ACTIVE_PIECE_SET.pieces,
          position: fen,
          boardOrientation: orientation,
          allowDragging,
          onPieceDrop,
          onSquareClick: allowDragging ? handleSquareClick : undefined,
          onPieceDrag: allowDragging ? handlePieceDrag : undefined,
          onPieceDragCancel: allowDragging ? handlePieceDragCancel : undefined,
          allowDrawingArrows: false,
          showNotation: true,
          showAnimations: !reducedMotion,
          animationDurationInMs: reducedMotion ? 0 : 150,
          lightSquareStyle: { backgroundColor: "var(--board-light)" },
          darkSquareStyle: { backgroundColor: "var(--board-dark)" },
          dropSquareStyle: { boxShadow: "inset 0 0 0 2px var(--accent)" },
          lightSquareNotationStyle: { color: "var(--board-dark)" },
          darkSquareNotationStyle: { color: "var(--board-light)" },
          squareStyles,
          arrows,
          alphaNotationStyle: {
            fontFamily: "var(--font-mono)",
            fontSize: "10px",
            fontWeight: 500,
          },
          numericNotationStyle: {
            fontFamily: "var(--font-mono)",
            fontSize: "10px",
            fontWeight: 500,
          },
          boardStyle: {
            borderRadius: "2px",
            border: "1px solid var(--line-strong)",
          },
        }}
      />
    </div>
  );
}
