import { Chessboard, type Arrow, type PieceDropHandlerArgs } from "react-chessboard";
import { ACTIVE_PIECE_SET } from "./PieceSet";

interface ChessBoardViewProps {
  id?: string;
  fen: string;
  orientation: "white" | "black";
  lastMoveUci: string | null;
  bestMoveArrowUci: string | null;
  accentColor: string;
  allowDragging?: boolean;
  onPieceDrop?: (args: PieceDropHandlerArgs) => boolean;
}

export function ChessBoardView({
  id = "review-board",
  fen,
  orientation,
  lastMoveUci,
  bestMoveArrowUci,
  accentColor,
  allowDragging = false,
  onPieceDrop,
}: ChessBoardViewProps) {
  const squareStyles: Record<string, React.CSSProperties> = {};
  if (lastMoveUci && lastMoveUci.length >= 4) {
    const from = lastMoveUci.slice(0, 2);
    const to = lastMoveUci.slice(2, 4);
    squareStyles[from] = { backgroundColor: "var(--board-last-move)" };
    squareStyles[to] = { backgroundColor: "var(--board-last-move)" };
  }

  const arrows: Arrow[] = [];
  if (bestMoveArrowUci && bestMoveArrowUci.length >= 4) {
    arrows.push({
      startSquare: bestMoveArrowUci.slice(0, 2),
      endSquare: bestMoveArrowUci.slice(2, 4),
      color: accentColor,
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
