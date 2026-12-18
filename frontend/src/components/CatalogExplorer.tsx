import { useEffect, useMemo, useState } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { Link } from "react-router-dom";
import {
  api,
  type CatalogTreeNode,
  type CatalogTreeResponse,
  type OpeningProgressItem,
} from "../lib/api";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import { ChessBoardView } from "./ChessBoardView";
import {
  FlipIcon,
  StepFirstIcon,
  StepLastIcon,
  StepNextIcon,
  StepPrevIcon,
} from "./Icons";
import styles from "./CatalogExplorer.module.css";

interface CatalogExplorerProps {
  tree: CatalogTreeResponse;
  theme: ThemeMode;
  progressByLine: Record<string, OpeningProgressItem>;
  onProgressUpdated: () => Promise<void>;
}

interface FlatTreeRow {
  node: CatalogTreeNode;
  depth: number;
}

function flattenTree(nodes: CatalogTreeNode[], depth = 0): FlatTreeRow[] {
  const out: FlatTreeRow[] = [];
  for (const node of nodes) {
    out.push({ node, depth });
    if (node.children.length > 0) {
      out.push(...flattenTree(node.children, depth + 1));
    }
  }
  return out;
}

function formatLineMoves(moves: string[]): string {
  const parts: string[] = [];
  for (let i = 0; i < moves.length; i += 1) {
    if (i % 2 === 0) {
      parts.push(`${Math.floor(i / 2) + 1}. ${moves[i]}`);
    } else {
      parts.push(moves[i]);
    }
  }
  return parts.join(" ");
}

function formatDueBadge(progress: OpeningProgressItem | undefined): string {
  if (!progress || progress.attempts === 0) return "New";
  const due = new Date(progress.due_at).getTime();
  if (due <= Date.now()) return `Due · Box ${progress.box}`;
  const days = Math.max(1, Math.ceil((due - Date.now()) / 86_400_000));
  return `Box ${progress.box} · ${days}d`;
}

function computePositionAtMoves(moves: string[], plyCount: number): { fen: string; lastUci: string | null } {
  const board = new Chess();
  let lastUci: string | null = null;
  const limit = Math.max(0, Math.min(plyCount, moves.length));
  for (let i = 0; i < limit; i += 1) {
    try {
      const mv = board.move(moves[i]);
      if (mv) {
        lastUci = `${mv.from}${mv.to}${mv.promotion ?? ""}`;
      }
    } catch {
      break;
    }
  }
  return { fen: board.fen(), lastUci };
}

export function CatalogExplorer({
  tree,
  theme,
  progressByLine,
  onProgressUpdated,
}: CatalogExplorerProps) {
  const flatRows = useMemo(() => flattenTree(tree.roots), [tree.roots]);
  const [selectedNode, setSelectedNode] = useState<CatalogTreeNode | null>(
    () => flatRows[0]?.node ?? null
  );
  const [viewPly, setViewPly] = useState<number>(() => flatRows[0]?.node.moves.length ?? 0);
  const [flipped, setFlipped] = useState(false);

  // Line drill state (drills any chosen tree node)
  const [drillNode, setDrillNode] = useState<CatalogTreeNode | null>(null);
  const [drillPly, setDrillPly] = useState(0);
  const [drillMistake, setDrillMistake] = useState(false);
  const [drillDone, setDrillDone] = useState(false);
  const [drillMsg, setDrillMsg] = useState<string | null>(null);

  useEffect(() => {
    const first = flatRows[0]?.node ?? null;
    setSelectedNode(first);
    setViewPly(first ? first.moves.length : 0);
    setDrillNode(null);
    setFlipped(false);
  }, [tree.family_id, flatRows]);

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  const orientation: "white" | "black" = flipped
    ? tree.chooser === "white"
      ? "black"
      : "white"
    : tree.chooser;

  function selectNode(node: CatalogTreeNode) {
    setDrillNode(null);
    setSelectedNode(node);
    setViewPly(node.moves.length);
  }

  function advanceOpponentMoves(targetMoves: string[], startPly: number, hadMistake: boolean) {
    let ply = startPly;
    while (ply < targetMoves.length) {
      const moveSide: "white" | "black" = ply % 2 === 0 ? "white" : "black";
      if (moveSide === tree.chooser) {
        break;
      }
      ply += 1;
    }
    setDrillPly(ply);
    if (ply >= targetMoves.length) {
      void finishLineDrill(hadMistake);
    } else {
      const hintSide = tree.chooser === "white" ? "White" : "Black";
      setDrillMsg(
        ply > startPly
          ? `Opponent played ${targetMoves[ply - 1]}. Your move as ${hintSide}.`
          : `Your move as ${hintSide}.`
      );
    }
  }

  async function finishLineDrill(hadMistake: boolean) {
    setDrillDone(true);
    if (!drillNode) return;
    try {
      const res = await api.submitOpeningProgress(drillNode.id, !hadMistake);
      await onProgressUpdated();
      setDrillMsg(
        hadMistake
          ? `Line finished with errors — reset to Box ${res.box} (due in ${res.interval_days}d).`
          : `Clean recall — moved to Box ${res.box} (next review in ${res.interval_days}d).`
      );
    } catch {
      setDrillMsg(hadMistake ? "Line finished with errors." : "Line recalled cleanly.");
    }
  }

  function startLineDrill(node: CatalogTreeNode) {
    setSelectedNode(node);
    setDrillNode(node);
    setDrillMistake(false);
    setDrillDone(false);

    let initialPly = 0;
    while (initialPly < node.moves.length) {
      const side: "white" | "black" = initialPly % 2 === 0 ? "white" : "black";
      if (side === tree.chooser) break;
      initialPly += 1;
    }
    setDrillPly(initialPly);
    if (initialPly >= node.moves.length) {
      setDrillDone(true);
      setDrillMsg("No chooser moves left along this branch.");
    } else if (initialPly > 0) {
      setDrillMsg(
        `Opponent starts ${node.moves[initialPly - 1]}. Play your move as ${tree.chooser}.`
      );
    } else {
      setDrillMsg(`Your move as ${tree.chooser}. Play ${node.moves.length} plies.`);
    }
  }

  function handleDrillDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (!drillNode || drillDone || !targetSquare) return false;
    const expectedSan = drillNode.moves[drillPly];
    if (!expectedSan) return false;

    const board = new Chess();
    for (let i = 0; i < drillPly; i += 1) {
      try {
        board.move(drillNode.moves[i]);
      } catch {
        return false;
      }
    }

    let attemptedSan = "";
    try {
      const mv = board.move({
        from: sourceSquare,
        to: targetSquare,
        promotion: "q",
      });
      if (!mv) return false;
      attemptedSan = mv.san;
    } catch {
      return false;
    }

    if (attemptedSan !== expectedSan) {
      setDrillMistake(true);
      setDrillMsg(`Played ${attemptedSan}. Expected line move: ${expectedSan}.`);
      return false;
    }

    const nextPly = drillPly + 1;
    if (nextPly >= drillNode.moves.length) {
      setDrillPly(nextPly);
      void finishLineDrill(drillMistake);
    } else {
      advanceOpponentMoves(drillNode.moves, nextPly, drillMistake);
    }
    return true;
  }

  const activeMoves = drillNode ? drillNode.moves : selectedNode?.moves ?? [];
  const activePly = drillNode ? drillPly : viewPly;
  const pos = computePositionAtMoves(activeMoves, activePly);

  return (
    <div className={styles.workspace}>
      <div className={styles.boardCol}>
        <ChessBoardView
          id={`catalog-explorer-${tree.family_id}`}
          fen={pos.fen}
          orientation={orientation}
          lastMoveUci={pos.lastUci}
          bestMoveArrowUci={null}
          accentColor={bestArrowColor}
          allowDragging={Boolean(drillNode && !drillDone)}
          onPieceDrop={handleDrillDrop}
        />

        {drillNode ? (
          <div className={`panel ${styles.drillBanner}`}>
            <div className={styles.drillTop}>
              <span className="section-label">
                Drilling line ({drillNode.eco_code || "Variation"})
              </span>
              <span className={`mono ${styles.muted}`}>
                {drillPly}/{drillNode.moves.length} plies
              </span>
            </div>
            <p className={styles.drillMsg}>{drillMsg}</p>
            <div className={styles.drillBtns}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => startLineDrill(drillNode)}
              >
                Retry line
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setDrillNode(null)}
              >
                Exit drill
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className={styles.transport}>
              <div className={styles.transportBtns}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={viewPly <= 0}
                  onClick={() => setViewPly(0)}
                  aria-label="Start"
                >
                  <StepFirstIcon />
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={viewPly <= 0}
                  onClick={() => setViewPly((p) => Math.max(0, p - 1))}
                  aria-label="Previous move"
                >
                  <StepPrevIcon />
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={viewPly >= activeMoves.length}
                  onClick={() => setViewPly((p) => Math.min(activeMoves.length, p + 1))}
                  aria-label="Next move"
                >
                  <StepNextIcon />
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={viewPly >= activeMoves.length}
                  onClick={() => setViewPly(activeMoves.length)}
                  aria-label="End"
                >
                  <StepLastIcon />
                </button>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setFlipped((f) => !f)}
              >
                <FlipIcon />
                <span>Flip</span>
              </button>
            </div>

            {selectedNode && (
              <div className={`panel ${styles.lineMeta}`}>
                <div className={styles.lineActions}>
                  <span className={`mono ${styles.ecoBadge}`}>
                    {selectedNode.eco_code ? `${selectedNode.eco_code} · ` : ""}
                    {selectedNode.eco_name || `${selectedNode.san} branch`}
                  </span>
                  <div className={styles.drillBtns}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => startLineDrill(selectedNode)}
                    >
                      Drill this line
                    </button>
                    <Link
                      to={`/practice?family=${encodeURIComponent(tree.family_id)}&variation=${encodeURIComponent(selectedNode.id)}`}
                      className="btn btn-secondary btn-sm"
                    >
                      Practice game
                    </Link>
                  </div>
                </div>
                <p className={`mono ${styles.lineMoves}`}>
                  {formatLineMoves(selectedNode.moves)}
                </p>
                <span className={`mono ${styles.muted}`}>
                  Leitner state: {formatDueBadge(progressByLine[selectedNode.id])} ·{" "}
                  {selectedNode.line_count} ECO lines pass through here
                </span>
              </div>
            )}
          </>
        )}
      </div>

      <aside className={`panel ${styles.treePanel}`}>
        <div className={styles.treeHeader}>
          <span className="section-label">Variation tree</span>
          <span className={`mono ${styles.muted}`}>
            {tree.total_lines} lines · {tree.total_nodes} nodes
          </span>
        </div>

        {flatRows.length === 0 ? (
          <p className={styles.muted}>No ECO moves recorded for this family.</p>
        ) : (
          <div className={styles.treeScroll}>
            {flatRows.map(({ node, depth }) => {
              const isSelected = selectedNode?.id === node.id;
              const moveNum = Math.ceil(node.ply / 2);
              const prefix = node.ply % 2 === 1 ? `${moveNum}.` : `${moveNum}...`;
              const prog = progressByLine[node.id];
              return (
                <div
                  key={node.id}
                  className={
                    isSelected ? `${styles.treeRow} ${styles.treeRowSelected}` : styles.treeRow
                  }
                  style={{ paddingLeft: `${6 + Math.min(depth, 10) * 14}px` }}
                >
                  <button
                    type="button"
                    className={styles.nodeSelectBtn}
                    onClick={() => selectNode(node)}
                  >
                    <span className={`mono ${styles.nodeSan}`}>
                      {prefix} {node.san}
                    </span>
                    {(node.eco_code || node.eco_name) && (
                      <span className={styles.nodeEcoName}>
                        {node.eco_code ? `${node.eco_code} ` : ""}
                        {node.eco_name || ""}
                      </span>
                    )}
                  </button>
                  <div className={styles.nodeRight}>
                    {prog && (
                      <span className={`mono ${styles.nodeCount}`}>B{prog.box}</span>
                    )}
                    <span className={`mono ${styles.nodeCount}`}>{node.line_count}</span>
                    <button
                      type="button"
                      className={styles.nodeDrillBtn}
                      onClick={() => startLineDrill(node)}
                      title={`Drill ${formatLineMoves(node.moves)}`}
                    >
                      Drill
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </aside>
    </div>
  );
}
