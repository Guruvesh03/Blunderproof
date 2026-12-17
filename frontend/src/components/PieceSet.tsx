import { defaultPieces, type PieceRenderObject } from "react-chessboard";

export interface PieceSetMeta {
  id: "standard";
  name: string;
  license: string;
  attribution: string;
  pieces: PieceRenderObject;
}

/**
 * Isolated PieceSet module so the open-licensed piece set can be swapped
 * without touching board or review components.
 */
export const ACTIVE_PIECE_SET: PieceSetMeta = {
  id: "standard",
  name: "react-chessboard Standard Vector Set",
  license: "MIT",
  attribution: "Ryan Gregory (react-chessboard)",
  pieces: defaultPieces,
};
