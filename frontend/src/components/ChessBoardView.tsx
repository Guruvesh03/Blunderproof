import { Chessboard, type Arrow, type PieceDropHandlerArgs } from "react-chessboard";
import { resolveCssColor } from "../lib/theme";
import { ACTIVE_PIECE_SET } from "./PieceSet";

interface ChessBoardViewProps {
  id?: string;
  fen: string;
  orientation: "white" | "black";
  lastMoveUci: string | null;
  selectedSquare?: string | null;
  bestMoveArrowUci: string | null;
  accentColor?: string;
  allowDragging?: boolean;
  onPieceDrop?: (args: PieceDropHandlerArgs) => boolean;
}

export function ChessBoardView({
  id = "review-board",
  fen,
  orientation,
  lastMoveUci,
  selectedSquare = null,
  bestMoveArrowUci,
  accentColor,
  allowDragging = false,
  onPieceDrop,
}: ChessBoardViewProps) {
  const squareStyles: Record<string, React.CSSProperties> = {};
  if (lastMoveUci && lastMoveUci.length >= 4) {
    const from = lastMoveUci.slice(0, 2);
    const to = lastMoveUci.slice(2, 4);
    squareStyles[from] = { backgroundColor: "var(--board-highlight)" };
    squareStyles[to] = { backgroundColor: "var(--board-highlight)" };
  }
  if (selectedSquare) {
    squareStyles[selectedSquare] = { backgroundColor: "var(--board-highlight)" };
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
    <Chessboard
      options={{
        id,
        pieces: ACTIVE_PIECE_SET.pieces,
        position: fen,
        boardOrientation: orientation,
        allowDragging,
        onPieceDrop,
        allowDrawingArrows: false,
        showNotation: true,
        showAnimations: true,
        animationDurationInMs: 150,
        lightSquareStyle: { backgroundColor: "var(--board-light)" },
        darkSquareStyle: { backgroundColor: "var(--board-dark)" },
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
  );
}
