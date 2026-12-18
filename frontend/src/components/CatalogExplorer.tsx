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
  hasChildren: boolean;
  isExpanded: boolean;
}

function collectInitialExpandedIds(
  nodes: CatalogTreeNode[],
  maxDepth: number,
  depth = 0,
  out = new Set<string>()
): Set<string> {
  for (const node of nodes) {
    if (node.children.length > 0 && depth < maxDepth) {
      out.add(node.id);
      collectInitialExpandedIds(node.children, maxDepth, depth + 1, out);
    }
  }
  return out;
}

function collectAllParentIds(nodes: CatalogTreeNode[], out = new Set<string>()): Set<string> {
  for (const node of nodes) {
    if (node.children.length > 0) {
      out.add(node.id);
      collectAllParentIds(node.children, out);
    }
  }
  return out;
}

function findAncestorIds(
  nodes: CatalogTreeNode[],
  targetId: string,
  path: string[] = []
): string[] | null {
  for (const node of nodes) {
    if (node.id === targetId) return path;
    if (node.children.length > 0) {
      const found = findAncestorIds(node.children, targetId, [...path, node.id]);
      if (found) return found;
    }
  }
  return null;
}

function flattenVisibleTree(
  nodes: CatalogTreeNode[],
  expandedIds: Set<string>,
  depth = 0
): FlatTreeRow[] {
  const out: FlatTreeRow[] = [];
  for (const node of nodes) {
    const hasChildren = node.children.length > 0;
    const isExpanded = hasChildren && expandedIds.has(node.id);
    out.push({ node, depth, hasChildren, isExpanded });
    if (isExpanded) {
      out.push(...flattenVisibleTree(node.children, expandedIds, depth + 1));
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
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() =>
    collectInitialExpandedIds(tree.roots, tree.total_nodes > 45 ? 2 : 99)
  );
  const visibleRows = useMemo(
    () => flattenVisibleTree(tree.roots, expandedIds),
    [tree.roots, expandedIds]
  );
  const [selectedNode, setSelectedNode] = useState<CatalogTreeNode | null>(
    () => tree.roots[0] ?? null
  );
  const [viewPly, setViewPly] = useState<number>(() => tree.roots[0]?.moves.length ?? 0);
  const [flipped, setFlipped] = useState(false);

  // Line drill state (drills any chosen tree node)
  const [drillNode, setDrillNode] = useState<CatalogTreeNode | null>(null);
  const [drillPly, setDrillPly] = useState(0);
  const [drillMistake, setDrillMistake] = useState(false);
  const [drillDone, setDrillDone] = useState(false);
  const [drillMsg, setDrillMsg] = useState<string | null>(null);

  useEffect(() => {
    const initialExpanded = collectInitialExpandedIds(
      tree.roots,
      tree.total_nodes > 45 ? 2 : 99
    );
    const first = tree.roots[0] ?? null;
    setExpandedIds(initialExpanded);
    setSelectedNode(first);
    setViewPly(first ? first.moves.length : 0);
    setDrillNode(null);
    setFlipped(false);
  }, [tree.family_id, tree.roots, tree.total_nodes]);

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  const orientation: "white" | "black" = flipped
    ? tree.chooser === "white"
      ? "black"
      : "white"
    : tree.chooser;

  function ensureAncestorsExpanded(nodeId: string) {
    const ancestors = findAncestorIds(tree.roots, nodeId);
    if (!ancestors || ancestors.length === 0) return;
    setExpandedIds((prev) => {
      let changed = false;
      const next = new Set(prev);
      for (const anc of ancestors) {
        if (!next.has(anc)) {
          next.add(anc);
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }

  function toggleExpand(nodeId: string) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(nodeId)) {
        next.delete(nodeId);
      } else {
        next.add(nodeId);
      }
      return next;
    });
  }

  function selectNode(node: CatalogTreeNode) {
    ensureAncestorsExpanded(node.id);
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
          <div className={`panel ${styles.drillBanner} bp-slide-down`}>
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
              <div className={`panel ${styles.lineMeta} bp-fade-in`}>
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
          <div className={styles.treeHeaderRight}>
            <span className={`mono ${styles.muted}`}>
              {tree.total_lines} lines · {tree.total_nodes} nodes
            </span>
            {tree.total_nodes > 1 && (
              <div className={styles.treeControls}>
                <button
                  type="button"
                  className={styles.treeMiniBtn}
                  onClick={() => setExpandedIds(collectAllParentIds(tree.roots))}
                >
                  Expand
                </button>
                <button
                  type="button"
                  className={styles.treeMiniBtn}
                  onClick={() => setExpandedIds(new Set())}
                >
                  Collapse
                </button>
              </div>
            )}
          </div>
        </div>

        {visibleRows.length === 0 ? (
          <p className={styles.muted}>No ECO moves recorded for this family.</p>
        ) : (
          <div className={styles.treeScroll}>
            {visibleRows.map(({ node, depth, hasChildren, isExpanded }) => {
              const isSelected = selectedNode?.id === node.id;
              const moveNum = Math.ceil(node.ply / 2);
              const prefix = node.ply % 2 === 1 ? `${moveNum}.` : `${moveNum}...`;
              const prog = progressByLine[node.id];
              return (
                <div
                  key={node.id}
                  className={`${
                    isSelected ? `${styles.treeRow} ${styles.treeRowSelected}` : styles.treeRow
                  } ${depth > 0 ? "bp-fade-in" : ""}`}
                  style={{ paddingLeft: `${6 + Math.min(depth, 10) * 14}px` }}
                >
                  {hasChildren ? (
                    <button
                      type="button"
                      className={styles.treeToggleBtn}
                      aria-expanded={isExpanded}
                      aria-label={
                        isExpanded
                          ? `Collapse ${prefix} ${node.san}`
                          : `Expand ${prefix} ${node.san}`
                      }
                      onClick={() => toggleExpand(node.id)}
                    >
                      <svg
                        className={
                          isExpanded
                            ? `${styles.treeChevron} ${styles.treeChevronOpen}`
                            : styles.treeChevron
                        }
                        width="10"
                        height="10"
                        viewBox="0 0 12 12"
                        fill="none"
                        aria-hidden="true"
                      >
                        <path
                          d="M4.25 2.5L7.75 6L4.25 9.5"
                          stroke="currentColor"
                          strokeWidth="1.5"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      </svg>
                    </button>
                  ) : (
                    <span className={styles.treeSpacer} aria-hidden="true" />
                  )}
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
