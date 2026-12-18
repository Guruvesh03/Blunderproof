import { useCallback, useEffect, useMemo, useState } from "react";
import { Chess } from "chess.js";
import type { PieceDropHandlerArgs } from "react-chessboard";
import { Link, useSearchParams } from "react-router-dom";
import { ChessBoardView } from "../components/ChessBoardView";
import {
  StepFirstIcon,
  StepLastIcon,
  StepNextIcon,
  StepPrevIcon,
} from "../components/Icons";
import {
  api,
  ApiError,
  type OpeningCourseDetail,
  type OpeningCourseSummary,
  type OpeningLine,
  type OpeningProgressItem,
  type OpeningReportRow,
  type OpeningsReportResponse,
} from "../lib/api";
import { resolveCssColor, type ThemeMode } from "../lib/theme";
import styles from "./OpeningsPage.module.css";

const STARTING_FEN = new Chess().fen();

type TopTab = "report" | "academy";
type CourseSection = "overview" | "learn" | "variations" | "traps" | "drill";
type TrapMode = "spring" | "avoid";

interface LineFrame {
  ply: number;
  san: string | null;
  uci: string | null;
  fen: string;
}

function buildLineFrames(moves: string[]): LineFrame[] {
  const frames: LineFrame[] = [{ ply: 0, san: null, uci: null, fen: STARTING_FEN }];
  try {
    const board = new Chess();
    moves.forEach((san, i) => {
      const mv = board.move(san);
      if (!mv) return;
      frames.push({
        ply: i + 1,
        san: mv.san,
        uci: `${mv.from}${mv.to}${mv.promotion ?? ""}`,
        fen: board.fen(),
      });
    });
  } catch {
    // Return valid prefix on malformed sequence.
  }
  return frames;
}

function formatEvalCp(cp: number | null): string {
  if (cp === null || cp === undefined) return "—";
  const val = (cp / 100).toFixed(2);
  return cp > 0 ? `+${val}` : val;
}

function formatDueStatus(progress: OpeningProgressItem | undefined): string {
  if (!progress || progress.attempts === 0) return "New · Box 0";
  const due = new Date(progress.due_at).getTime();
  if (due <= Date.now()) return `Due · Box ${progress.box}`;
  const daysLeft = Math.max(1, Math.ceil((due - Date.now()) / 86_400_000));
  return `Box ${progress.box} · in ${daysLeft}d`;
}

function colorForTurn(turn: "w" | "b"): "white" | "black" {
  return turn === "w" ? "white" : "black";
}

function startsWithMoves(lineMoves: string[], prefix: string[]): boolean {
  if (lineMoves.length < prefix.length) return false;
  for (let i = 0; i < prefix.length; i += 1) {
    if (lineMoves[i] !== prefix[i]) return false;
  }
  return true;
}

function formatLineText(moves: string[], maxPlies = 14): string {
  const out: string[] = [];
  for (let i = 0; i < Math.min(moves.length, maxPlies); i += 1) {
    if (i % 2 === 0) {
      out.push(`${Math.floor(i / 2) + 1}. ${moves[i]}`);
    } else {
      out.push(moves[i]);
    }
  }
  if (moves.length > maxPlies) out.push("...");
  return out.join(" ");
}

interface OpeningsPageProps {
  theme: ThemeMode;
}

export function OpeningsPage({ theme }: OpeningsPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab");
  const courseParam = searchParams.get("course");
  const activeTab: TopTab =
    rawTab === "academy" || Boolean(courseParam) ? "academy" : "report";

  // Report state
  const [report, setReport] = useState<OpeningsReportResponse | null>(null);
  const [reportLoading, setReportLoading] = useState(true);
  const [reportError, setReportError] = useState<string | null>(null);

  // Academy index + detail state
  const [courses, setCourses] = useState<OpeningCourseSummary[]>([]);
  const [coursesLoading, setCoursesLoading] = useState(true);
  const [coursesError, setCoursesError] = useState<string | null>(null);

  const [courseDetail, setCourseDetail] = useState<OpeningCourseDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [progressList, setProgressList] = useState<OpeningProgressItem[]>([]);

  // Course detail sub-views
  const [section, setSection] = useState<CourseSection>("overview");

  // Learn board state
  const [learnLineId, setLearnLineId] = useState<string>("");
  const [learnPly, setLearnPly] = useState(0);

  // Traps board state
  const [selectedTrapId, setSelectedTrapId] = useState<string>("");
  const [trapMode, setTrapMode] = useState<TrapMode>("spring");
  const [trapPly, setTrapPly] = useState(0);
  const [trapFeedback, setTrapFeedback] = useState<string | null>(null);
  const [trapStatus, setTrapStatus] = useState<"active" | "done" | "fell">("active");

  // Drill state
  const [drillTargetLineId, setDrillTargetLineId] = useState<string>("");
  const [drillPlayedMoves, setDrillPlayedMoves] = useState<string[]>([]);
  const [drillLastUci, setDrillLastUci] = useState<string | null>(null);
  const [drillFeedback, setDrillFeedback] = useState<string | null>(null);
  const [drillHadMistake, setDrillHadMistake] = useState(false);
  const [drillCompleted, setDrillCompleted] = useState(false);

  const bestArrowColor = useMemo(
    () => resolveCssColor("--cls-best") || "var(--cls-best)",
    [theme]
  );

  const refreshProgress = useCallback(async () => {
    try {
      const items = await api.getOpeningProgress();
      setProgressList(items);
    } catch {
      // Ignore transient failure.
    }
  }, []);

  useEffect(() => {
    let active = true;
    setReportLoading(true);
    api
      .getOpeningsReport()
      .then((data) => {
        if (!active) return;
        setReport(data);
        setReportError(null);
      })
      .catch((err) => {
        if (!active) return;
        setReportError(
          err instanceof ApiError ? err.message : "Failed to load openings report."
        );
      })
      .finally(() => {
        if (active) setReportLoading(false);
      });

    setCoursesLoading(true);
    api
      .getOpeningCourses()
      .then((data) => {
        if (!active) return;
        setCourses(data);
        setCoursesError(null);
      })
      .catch((err) => {
        if (!active) return;
        setCoursesError(
          err instanceof ApiError ? err.message : "Failed to load opening courses."
        );
      })
      .finally(() => {
        if (active) setCoursesLoading(false);
      });

    void refreshProgress();
    return () => {
      active = false;
    };
  }, [refreshProgress]);

  useEffect(() => {
    if (!courseParam) {
      setCourseDetail(null);
      setDetailError(null);
      return;
    }

    let active = true;
    setDetailLoading(true);
    api
      .getOpeningCourse(courseParam)
      .then((detail) => {
        if (!active) return;
        setCourseDetail(detail);
        setDetailError(null);
        setSection("overview");
        const firstMain =
          detail.lines.find((l) => l.kind === "main") ?? detail.lines[0] ?? null;
        if (firstMain) {
          setLearnLineId(firstMain.id);
          setLearnPly(0);
          setDrillTargetLineId(firstMain.id);
        }
        const firstTrap = detail.lines.find((l) => l.kind === "trap" || l.trap !== null);
        setSelectedTrapId(firstTrap?.id ?? "");
        setTrapMode("spring");
      })
      .catch((err) => {
        if (!active) return;
        setCourseDetail(null);
        setDetailError(
          err instanceof ApiError ? err.message : "Failed to load opening course."
        );
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [courseParam]);

  const progressByLine = useMemo(() => {
    const map: Record<string, OpeningProgressItem> = {};
    for (const item of progressList) {
      map[item.line_id] = item;
    }
    return map;
  }, [progressList]);

  // Helper to update URL cleanly
  function selectTopTab(tab: TopTab) {
    const next = new URLSearchParams(searchParams);
    next.set("tab", tab);
    if (tab === "report") {
      next.delete("course");
    }
    setSearchParams(next);
  }

  function openCourse(courseId: string) {
    const next = new URLSearchParams(searchParams);
    next.set("tab", "academy");
    next.set("course", courseId);
    setSearchParams(next);
  }

  function closeCourse() {
    const next = new URLSearchParams(searchParams);
    next.set("tab", "academy");
    next.delete("course");
    setSearchParams(next);
  }

  // ---- Learn view calculations ----
  const activeLearnLine: OpeningLine | null = useMemo(() => {
    if (!courseDetail?.lines.length) return null;
    return (
      courseDetail.lines.find((l) => l.id === learnLineId) ?? courseDetail.lines[0]
    );
  }, [courseDetail, learnLineId]);

  const learnFrames = useMemo(
    () => (activeLearnLine ? buildLineFrames(activeLearnLine.moves) : []),
    [activeLearnLine]
  );
  const clampedLearnPly = Math.min(learnPly, Math.max(0, learnFrames.length - 1));
  const currentLearnFrame = learnFrames[clampedLearnPly] ?? {
    ply: 0,
    san: null,
    uci: null,
    fen: STARTING_FEN,
  };
  const currentLearnNote = useMemo(() => {
    if (!activeLearnLine || clampedLearnPly === 0) return null;
    return (
      activeLearnLine.notes.find((n) => n.ply === clampedLearnPly)?.text ?? null
    );
  }, [activeLearnLine, clampedLearnPly]);

  // ---- Trap trainer calculations & initialization ----
  const trapLines = useMemo(() => {
    if (!courseDetail) return [];
    return courseDetail.lines.filter((l) => l.kind === "trap" || l.trap !== null);
  }, [courseDetail]);

  const activeTrapLine: OpeningLine | null = useMemo(() => {
    if (!trapLines.length) return null;
    return trapLines.find((t) => t.id === selectedTrapId) ?? trapLines[0];
  }, [trapLines, selectedTrapId]);

  const trapFrames = useMemo(
    () => (activeTrapLine ? buildLineFrames(activeTrapLine.moves) : []),
    [activeTrapLine]
  );

  const resetTrapTrainer = useCallback(
    (line: OpeningLine | null, mode: TrapMode) => {
      if (!line?.trap) {
        setTrapPly(0);
        setTrapFeedback(null);
        setTrapStatus("active");
        return;
      }
      const benefit = line.side_to_benefit ?? courseDetail?.side ?? "white";
      if (mode === "spring") {
        // Position right before bait_ply (or sucker_ply if bait belongs to opponent).
        const frames = buildLineFrames(line.moves);
        const beforeBait = Math.max(0, line.trap.bait_ply - 1);
        const turnBeforeBait = new Chess(frames[beforeBait]?.fen ?? STARTING_FEN).turn();
        const startAt =
          colorForTurn(turnBeforeBait) === benefit
            ? beforeBait
            : Math.min(frames.length - 1, line.trap.sucker_ply);
        setTrapPly(startAt);
        setTrapStatus("active");
        setTrapFeedback(
          startAt < line.trap.sucker_ply
            ? `Play ${benefit}'s bait move to set the trap.`
            : `Play ${benefit}'s refutation sequence.`
        );
      } else {
        // "Avoid it": position immediately before sucker_ply so human avoids the blunder.
        const startAt = Math.max(0, line.trap.sucker_ply - 1);
        const victimSide = benefit === "white" ? "black" : "white";
        setTrapPly(startAt);
        setTrapStatus("active");
        setTrapFeedback(
          `As ${victimSide}, avoid ${line.moves[line.trap.sucker_ply - 1]} and find a sound continuation.`
        );
      }
    },
    [courseDetail?.side]
  );

  useEffect(() => {
    if (section === "traps" && activeTrapLine) {
      resetTrapTrainer(activeTrapLine, trapMode);
    }
  }, [section, activeTrapLine, trapMode, resetTrapTrainer]);

  function handleTrapDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (
      !activeTrapLine?.trap ||
      !courseDetail ||
      trapStatus !== "active" ||
      !targetSquare ||
      sourceSquare === targetSquare
    ) {
      return false;
    }

    const curFrame = trapFrames[trapPly];
    if (!curFrame) return false;

    let playedSan = "";
    let playedUci = "";
    try {
      const board = new Chess(curFrame.fen);
      const mv = board.move({ from: sourceSquare, to: targetSquare, promotion: "q" });
      if (!mv) return false;
      playedSan = mv.san;
      playedUci = `${mv.from}${mv.to}${mv.promotion ?? ""}`;
    } catch {
      return false;
    }

    if (trapMode === "spring") {
      const expectedNext = trapFrames[trapPly + 1];
      if (!expectedNext) return false;

      if (playedUci !== expectedNext.uci) {
        setTrapFeedback(
          `You played ${playedSan}. To spring this trap, play ${expectedNext.san}.`
        );
        return false;
      }

      // Advance player's move and auto-play opponent's next move (sucker capture / forced defense).
      let nextIdx = trapPly + 1;
      if (nextIdx + 1 < trapFrames.length) {
        nextIdx += 1;
        setTrapPly(nextIdx);
        if (nextIdx >= trapFrames.length - 1) {
          setTrapStatus("done");
          setTrapFeedback("Trap sprung cleanly.");
        } else {
          const note = activeTrapLine.notes.find((n) => n.ply === nextIdx)?.text;
          setTrapFeedback(note || `Opponent responded with ${trapFrames[nextIdx].san}. Keep going.`);
        }
      } else {
        setTrapPly(nextIdx);
        setTrapStatus("done");
        setTrapFeedback("Trap sprung cleanly.");
      }
      return true;
    }

    // "Avoid it": user must NOT play sucker_ply.
    const suckerFrame = trapFrames[activeTrapLine.trap.sucker_ply];
    if (suckerFrame && playedUci === suckerFrame.uci) {
      setTrapPly(activeTrapLine.trap.sucker_ply);
      setTrapStatus("fell");
      setTrapFeedback(
        `${playedSan} walks directly into the trap. Refutation: ${activeTrapLine.trap.refutation_moves.join(" ")}.`
      );
      return true;
    }

    // Check whether the user's sound move matches a recommended non-trap line in the same course.
    const prefix = activeTrapLine.moves.slice(0, activeTrapLine.trap.sucker_ply - 1);
    const matchingSafeLines = courseDetail.lines.filter(
      (l) =>
        l.kind !== "trap" &&
        startsWithMoves(l.moves, [...prefix, playedSan])
    );

    setTrapStatus("done");
    if (matchingSafeLines.length > 0) {
      setTrapFeedback(
        `Good move (${playedSan}) — matches ${matchingSafeLines[0].name} and avoids ${suckerFrame?.san}.`
      );
    } else {
      const courseAlts = courseDetail.lines
        .filter((l) => l.kind !== "trap" && startsWithMoves(l.moves, prefix) && l.moves.length > prefix.length)
        .map((l) => l.moves[prefix.length]);
      const altHint =
        courseAlts.length > 0
          ? ` Course also covers: ${Array.from(new Set(courseAlts)).join(", ")}.`
          : "";
      setTrapFeedback(
        `Safe response (${playedSan}): you avoided ${suckerFrame?.san} and sidestepped ${activeTrapLine.trap.refutation_moves[0]}.${altHint}`
      );
    }
    return true;
  }

  // ---- Drill trainer calculations & progression ----
  const drillableLines = useMemo(() => {
    if (!courseDetail) return [];
    const nonTrap = courseDetail.lines.filter((l) => l.kind !== "trap");
    return nonTrap.length > 0 ? nonTrap : courseDetail.lines;
  }, [courseDetail]);

  const activeDrillLine: OpeningLine | null = useMemo(() => {
    if (!drillableLines.length) return null;
    return (
      drillableLines.find((l) => l.id === drillTargetLineId) ?? drillableLines[0]
    );
  }, [drillableLines, drillTargetLineId]);

  const startDrillLine = useCallback(
    (line: OpeningLine | null, allLines: OpeningLine[]) => {
      if (!line || !courseDetail) return;
      const mySide = line.side_to_benefit ?? courseDetail.side;
      setDrillTargetLineId(line.id);
      setDrillHadMistake(false);
      setDrillCompleted(false);
      setDrillFeedback(null);

      if (mySide === "white") {
        setDrillPlayedMoves([]);
        setDrillLastUci(null);
        setDrillFeedback("Your move as White.");
      } else {
        // Opponent plays move 1 (choosing among known White continuations across lines).
        const candidates = allLines.filter((l) => l.moves.length > 0);
        const pickedLine =
          candidates.find((l) => l.id === line.id) ?? candidates[0] ?? line;
        const firstSan = pickedLine.moves[0];
        if (!firstSan) {
          setDrillPlayedMoves([]);
          setDrillLastUci(null);
          return;
        }
        const b = new Chess();
        const mv = b.move(firstSan);
        setDrillPlayedMoves([firstSan]);
        setDrillLastUci(mv ? `${mv.from}${mv.to}${mv.promotion ?? ""}` : null);
        setDrillFeedback(`Opponent opened ${firstSan}. Find the course reply.`);
      }
    },
    [courseDetail]
  );

  useEffect(() => {
    if (section === "drill" && activeDrillLine && drillPlayedMoves.length === 0 && !drillCompleted) {
      startDrillLine(activeDrillLine, drillableLines);
    }
  }, [section, activeDrillLine, drillableLines, drillPlayedMoves.length, drillCompleted, startDrillLine]);

  const drillCurrentFen = useMemo(() => {
    const b = new Chess();
    for (const san of drillPlayedMoves) {
      if (!b.move(san)) break;
    }
    return b.fen();
  }, [drillPlayedMoves]);

  async function completeLineDrill(lineId: string, mistakeOccurred: boolean) {
    setDrillCompleted(true);
    try {
      const updated = await api.submitOpeningProgress(lineId, !mistakeOccurred);
      await refreshProgress();
      setDrillFeedback(
        mistakeOccurred
          ? `Line finished with corrections — reset to Box ${updated.box} (${updated.interval_days}d).`
          : `Clean recall — advanced to Box ${updated.box} (next review in ${updated.interval_days}d).`
      );
    } catch {
      setDrillFeedback("Line complete.");
    }
  }

  function handleDrillDrop({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean {
    if (
      !courseDetail ||
      !activeDrillLine ||
      drillCompleted ||
      !targetSquare ||
      sourceSquare === targetSquare
    ) {
      return false;
    }

    const mySide = activeDrillLine.side_to_benefit ?? courseDetail.side;
    const plyIdx = drillPlayedMoves.length;

    let playedSan = "";
    let playedUci = "";
    try {
      const board = new Chess(drillCurrentFen);
      if (colorForTurn(board.turn()) !== mySide) return false;
      const mv = board.move({ from: sourceSquare, to: targetSquare, promotion: "q" });
      if (!mv) return false;
      playedSan = mv.san;
      playedUci = `${mv.from}${mv.to}${mv.promotion ?? ""}`;
    } catch {
      return false;
    }

    // Collect valid course continuations matching current prefix for my side.
    const matchingLines = drillableLines.filter(
      (l) =>
        (l.side_to_benefit ?? courseDetail.side) === mySide &&
        startsWithMoves(l.moves, drillPlayedMoves) &&
        l.moves.length > plyIdx
    );

    const candidateLines =
      matchingLines.length > 0
        ? matchingLines
        : startsWithMoves(activeDrillLine.moves, drillPlayedMoves) &&
            activeDrillLine.moves.length > plyIdx
          ? [activeDrillLine]
          : [];

    const matchedLine = candidateLines.find((l) => l.moves[plyIdx] === playedSan);
    const primaryLine = candidateLines[0] ?? activeDrillLine;
    const expectedSan = primaryLine.moves[plyIdx];

    if (!matchedLine) {
      setDrillHadMistake(true);
      const note = primaryLine.notes.find((n) => n.ply === plyIdx + 1)?.text;
      setDrillFeedback(
        `You played ${playedSan}. Course prefers ${expectedSan}.${note ? ` ${note}` : ""}`
      );
      return false;
    }

    const afterMyMoves = [...drillPlayedMoves, playedSan];
    const lineIdForProgress =
      matchingLines.find((l) => l.id === activeDrillLine.id)?.id ?? matchedLine.id;

    // Check if the line finishes immediately after my move.
    const nextCandidates = drillableLines.filter(
      (l) =>
        startsWithMoves(l.moves, afterMyMoves) && l.moves.length > afterMyMoves.length
    );

    if (nextCandidates.length === 0) {
      setDrillPlayedMoves(afterMyMoves);
      setDrillLastUci(playedUci);
      void completeLineDrill(lineIdForProgress, drillHadMistake);
      return true;
    }

    // App picks one of the known opponent continuations at this position.
    const oppOptions: Array<{ san: string; line: OpeningLine }> = [];
    const seenOppSans = new Set<string>();
    for (const candidate of nextCandidates) {
      const oppSan = candidate.moves[afterMyMoves.length];
      if (!seenOppSans.has(oppSan)) {
        seenOppSans.add(oppSan);
        oppOptions.push({ san: oppSan, line: candidate });
      }
    }

    const chosen = oppOptions[Math.floor(Math.random() * oppOptions.length)];
    const afterOppMoves = [...afterMyMoves, chosen.san];
    let oppUci = playedUci;
    try {
      const b = new Chess();
      for (const s of afterMyMoves) b.move(s);
      const omv = b.move(chosen.san);
      if (omv) oppUci = `${omv.from}${omv.to}${omv.promotion ?? ""}`;
    } catch {
      // Keep fallback.
    }

    setDrillTargetLineId(chosen.line.id);
    setDrillPlayedMoves(afterOppMoves);
    setDrillLastUci(oppUci);

    const hasMoreForMe = chosen.line.moves.length > afterOppMoves.length;
    if (!hasMoreForMe) {
      void completeLineDrill(chosen.line.id, drillHadMistake);
    } else {
      const note = matchedLine.notes.find((n) => n.ply === plyIdx + 1)?.text;
      setDrillFeedback(
        note
          ? `${playedSan} (${note}) · Opponent played ${chosen.san}.`
          : `Opponent played ${chosen.san}. Continue the line.`
      );
    }
    return true;
  }

  // Group courses by side for Academy index
  const whiteCourses = useMemo(
    () => courses.filter((c) => c.side === "white"),
    [courses]
  );
  const blackCourses = useMemo(
    () => courses.filter((c) => c.side === "black"),
    [courses]
  );

  function renderReportTable(rows: OpeningReportRow[], label: string) {
    return (
      <section className={styles.reportSection}>
        <div className={styles.sectionHeader}>
          <div>
            <span className="section-label">Repertoire</span>
            <h2>{label}</h2>
          </div>
          <span className={`mono ${styles.muted}`}>{rows.length} families</span>
        </div>

        {rows.length === 0 ? (
          <p className={styles.muted}>No stored games played as {label.toLowerCase()} yet.</p>
        ) : (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Opening family</th>
                  <th className={styles.numCol}>Games</th>
                  <th className={styles.numCol}>W-D-L</th>
                  <th className={styles.numCol}>Score</th>
                  <th className={styles.numCol}>Accuracy</th>
                  <th className={styles.numCol}>Eval @20</th>
                  <th>Left book</th>
                  <th>Top opponent replies</th>
                  <th>Academy</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.side}-${row.family}`}>
                    <td>
                      {row.eco && (
                        <span className={`mono ${styles.ecoCode}`}>{row.eco}</span>
                      )}
                      <span className={styles.familyName}>{row.family}</span>
                    </td>
                    <td className={`mono ${styles.numCol}`}>{row.games}</td>
                    <td className={`mono ${styles.numCol}`}>
                      {row.wins}-{row.draws}-{row.losses}
                    </td>
                    <td className={`mono ${styles.numCol}`}>{row.score_pct.toFixed(0)}%</td>
                    <td className={`mono ${styles.numCol}`}>
                      {row.avg_accuracy !== null ? `${row.avg_accuracy.toFixed(1)}%` : "—"}
                    </td>
                    <td className={`mono ${styles.numCol}`}>
                      {formatEvalCp(row.avg_eval_ply20_cp)}
                    </td>
                    <td className="mono">
                      {row.common_leave_book
                        ? `${row.common_leave_book.label} (${row.common_leave_book.count})`
                        : "—"}
                    </td>
                    <td className={styles.repliesCell}>
                      {row.opponent_replies.length > 0
                        ? row.opponent_replies
                            .map((rep) => `${rep.label} (${rep.count})`)
                            .join(", ")
                        : "—"}
                    </td>
                    <td>
                      {row.matching_course_id ? (
                        <button
                          type="button"
                          className={styles.linkBtn}
                          onClick={() => openCourse(row.matching_course_id!)}
                        >
                          Open course
                        </button>
                      ) : (
                        <span className={styles.muted}>—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    );
  }

  function renderCourseList(list: OpeningCourseSummary[], heading: string) {
    return (
      <section className={styles.courseGroup}>
        <div className={styles.sectionHeader}>
          <div>
            <span className="section-label">Courses</span>
            <h2>{heading}</h2>
          </div>
          <span className={`mono ${styles.muted}`}>{list.length} available</span>
        </div>

        {list.length === 0 ? (
          <p className={styles.muted}>No courses published for this side yet.</p>
        ) : (
          <div className={styles.courseList}>
            {list.map((c) => (
              <div key={c.id} className={styles.courseRow}>
                <div className={styles.courseRowTop}>
                  <div className={styles.courseTitleLine}>
                    <button
                      type="button"
                      className={styles.courseTitleBtn}
                      onClick={() => openCourse(c.id)}
                    >
                      {c.title}
                    </button>
                    {!c.reviewed && (
                      <span className={styles.unreviewedTag}>
                        <span className={styles.unreviewedDot} />
                        <span>unreviewed</span>
                      </span>
                    )}
                  </div>
                  <div className={styles.courseMeta}>
                    <span className="mono">{c.eco.join(", ")}</span>
                    <span className="mono">
                      {c.line_count} lines · {c.trap_count} traps
                    </span>
                  </div>
                </div>
                <p className={styles.courseSummary}>{c.summary}</p>
                <div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => openCourse(c.id)}
                  >
                    Study course
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    );
  }

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Repertoire & Study</span>
          <h1>Openings</h1>
        </div>
      </header>

      <div className={styles.tabs} role="tablist" aria-label="Openings sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "report"}
          className={
            activeTab === "report" ? `${styles.tab} ${styles.tabActive}` : styles.tab
          }
          onClick={() => selectTopTab("report")}
        >
          Your openings
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "academy"}
          className={
            activeTab === "academy" ? `${styles.tab} ${styles.tabActive}` : styles.tab
          }
          onClick={() => selectTopTab("academy")}
        >
          Academy
        </button>
      </div>

      {activeTab === "report" ? (
        reportLoading ? (
          <p className={styles.muted}>Building your opening report.</p>
        ) : reportError ? (
          <p className={styles.errorText}>{reportError}</p>
        ) : !report || report.total_games === 0 ? (
          <div className={`panel ${styles.emptyCard}`}>
            <h2>No stored games yet</h2>
            <p className={styles.bodyText}>
              Sync recent games from Chess.com or import PGN files to compile your
              opening scores, book departure moves, and evaluation at ply 20.
            </p>
            <div>
              <Link to="/games" className="btn btn-secondary btn-sm">
                Go to Games
              </Link>
            </div>
          </div>
        ) : (
          <div className={styles.flow}>
            {report.summary_lines.length > 0 && (
              <div className={styles.readingBlock}>
                <span className="section-label">
                  Reading across {report.total_games} games
                </span>
                <div className={styles.readingLines}>
                  {report.summary_lines.map((line, i) => (
                    <p key={i} className={styles.readingSentence}>
                      {line}
                    </p>
                  ))}
                </div>
              </div>
            )}

            {renderReportTable(report.white, "As White")}
            {renderReportTable(report.black, "As Black")}
          </div>
        )
      ) : courseParam ? (
        detailLoading ? (
          <p className={styles.muted}>Loading course.</p>
        ) : detailError || !courseDetail ? (
          <div className={`panel ${styles.emptyCard}`}>
            <p className={styles.errorText}>{detailError || "Course not found."}</p>
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={closeCourse}
              >
                Back to Academy
              </button>
            </div>
          </div>
        ) : (
          <div className={styles.courseDetail}>
            <div className={styles.courseHeader}>
              <button
                type="button"
                className={styles.backLink}
                onClick={closeCourse}
              >
                ← Academy
              </button>
              <div className={styles.courseHeadlineRow}>
                <h2>{courseDetail.title}</h2>
                {!courseDetail.reviewed && (
                  <span className={styles.unreviewedTag}>
                    <span className={styles.unreviewedDot} />
                    <span>unreviewed</span>
                  </span>
                )}
              </div>
              <div className={styles.courseMeta}>
                <span className={styles.capText}>{courseDetail.side}</span>
                <span className="mono">{courseDetail.eco.join(", ")}</span>
              </div>
            </div>

            <div className={styles.subTabs} role="tablist" aria-label="Course study views">
              {(
                [
                  ["overview", "Summary & ideas"],
                  ["learn", "Learn"],
                  ["variations", "Variations"],
                  ["traps", "Traps"],
                  ["drill", "Drill"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={section === key}
                  className={
                    section === key
                      ? `${styles.subTab} ${styles.subTabActive}`
                      : styles.subTab
                  }
                  onClick={() => setSection(key)}
                >
                  {label}
                </button>
              ))}
            </div>

            {section === "overview" && (
              <div className={styles.overviewFlow}>
                <p className={styles.leadText}>{courseDetail.summary}</p>

                <div className={styles.twoCol}>
                  <div className={styles.listSection}>
                    <span className="section-label">Key ideas</span>
                    <ul className={styles.plainList}>
                      {courseDetail.ideas.map((idea, i) => (
                        <li key={i}>{idea}</li>
                      ))}
                    </ul>
                  </div>

                  <div className={styles.listSection}>
                    <span className="section-label">Typical plans</span>
                    <ul className={styles.plainList}>
                      {courseDetail.plans.map((plan, i) => (
                        <li key={i}>{plan}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                {courseDetail.structures.length > 0 && (
                  <div className={styles.listSection}>
                    <span className="section-label">Pawn structures</span>
                    <div className={styles.structuresList}>
                      {courseDetail.structures.map((st, i) => (
                        <div key={i} className={styles.structureRow}>
                          <strong>{st.name}</strong>
                          <p className={styles.muted}>{st.description}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {courseDetail.mistakes_to_avoid.length > 0 && (
                  <div className={styles.listSection}>
                    <span className="section-label">Mistakes to avoid</span>
                    <ul className={styles.plainList}>
                      {courseDetail.mistakes_to_avoid.map((mistake, i) => (
                        <li key={i}>{mistake}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}

            {section === "learn" && activeLearnLine && (
              <div className={styles.boardWorkspace}>
                <div className={styles.boardColumn}>
                  <div className={styles.boardFrame}>
                    <ChessBoardView
                      id="openings-learn-board"
                      fen={currentLearnFrame.fen}
                      orientation={activeLearnLine.side_to_benefit ?? courseDetail.side}
                      lastMoveUci={currentLearnFrame.uci}
                      bestMoveArrowUci={null}
                      accentColor={bestArrowColor}
                    />
                  </div>
                  <div className={styles.transportBar}>
                    <div className={styles.transportBtns}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={clampedLearnPly === 0}
                        onClick={() => setLearnPly(0)}
                        aria-label="Start"
                      >
                        <StepFirstIcon />
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={clampedLearnPly === 0}
                        onClick={() => setLearnPly((p) => Math.max(0, p - 1))}
                        aria-label="Previous"
                      >
                        <StepPrevIcon />
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={clampedLearnPly >= learnFrames.length - 1}
                        onClick={() =>
                          setLearnPly((p) => Math.min(learnFrames.length - 1, p + 1))
                        }
                        aria-label="Next"
                      >
                        <StepNextIcon />
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={clampedLearnPly >= learnFrames.length - 1}
                        onClick={() => setLearnPly(learnFrames.length - 1)}
                        aria-label="End"
                      >
                        <StepLastIcon />
                      </button>
                    </div>
                    <span className={`mono ${styles.muted}`}>
                      Ply {clampedLearnPly} / {Math.max(0, learnFrames.length - 1)}
                    </span>
                  </div>
                </div>

                <aside className={styles.sideColumn}>
                  <div className={`panel ${styles.studyPanel}`}>
                    <label htmlFor="learn-line-select" className="section-label">
                      Select line
                    </label>
                    <select
                      id="learn-line-select"
                      className="select"
                      value={activeLearnLine.id}
                      onChange={(e) => {
                        setLearnLineId(e.target.value);
                        setLearnPly(0);
                      }}
                    >
                      {courseDetail.lines.map((ln) => (
                        <option key={ln.id} value={ln.id}>
                          [{ln.kind}] {ln.name}
                        </option>
                      ))}
                    </select>

                    <div className={styles.moveChips}>
                      {learnFrames.slice(1).map((frame) => {
                        const isOdd = frame.ply % 2 === 1;
                        const label = isOdd
                          ? `${Math.ceil(frame.ply / 2)}. ${frame.san}`
                          : frame.san;
                        const active = clampedLearnPly === frame.ply;
                        return (
                          <button
                            key={frame.ply}
                            type="button"
                            className={
                              active
                                ? `${styles.moveChip} ${styles.moveChipActive}`
                                : styles.moveChip
                            }
                            onClick={() => setLearnPly(frame.ply)}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>

                    <div className={styles.noteBox}>
                      <span className="section-label">
                        {clampedLearnPly === 0
                          ? "Starting note"
                          : `Move ${Math.ceil(clampedLearnPly / 2)} note`}
                      </span>
                      <p className={styles.bodyText}>
                        {clampedLearnPly === 0
                          ? courseDetail.summary
                          : currentLearnNote ||
                            `${currentLearnFrame.san} keeps development and central control on track.`}
                      </p>
                    </div>
                  </div>
                </aside>
              </div>
            )}

            {section === "variations" && (
              <div className={styles.variationsList}>
                {courseDetail.lines.map((ln) => {
                  const prog = progressByLine[ln.id];
                  return (
                    <div key={ln.id} className={styles.variationRow}>
                      <div className={styles.variationTop}>
                        <div>
                          <span className="section-label">{ln.kind}</span>
                          <h3>{ln.name}</h3>
                        </div>
                        <span className={`mono ${styles.muted}`}>
                          {formatDueStatus(prog)}
                        </span>
                      </div>
                      <p className={`mono ${styles.lineText}`}>
                        {formatLineText(ln.moves, 24)}
                      </p>
                      <div className={styles.variationActions}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => {
                            setLearnLineId(ln.id);
                            setLearnPly(0);
                            setSection("learn");
                          }}
                        >
                          Step in Learn
                        </button>
                        {ln.kind === "trap" || ln.trap ? (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              setSelectedTrapId(ln.id);
                              setSection("traps");
                            }}
                          >
                            Practice trap
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              setSection("drill");
                              startDrillLine(ln, drillableLines);
                            }}
                          >
                            Drill this line
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {section === "traps" && (
              trapLines.length === 0 || !activeTrapLine ? (
                <p className={styles.muted}>No trap lines included in this course yet.</p>
              ) : (
                <div className={styles.boardWorkspace}>
                  <div className={styles.boardColumn}>
                    <div className={styles.boardFrame}>
                      <ChessBoardView
                        id="openings-trap-board"
                        fen={trapFrames[trapPly]?.fen ?? STARTING_FEN}
                        orientation={
                          trapMode === "spring"
                            ? activeTrapLine.side_to_benefit ?? courseDetail.side
                            : (activeTrapLine.side_to_benefit ?? courseDetail.side) ===
                                "white"
                              ? "black"
                              : "white"
                        }
                        lastMoveUci={trapFrames[trapPly]?.uci ?? null}
                        bestMoveArrowUci={null}
                        accentColor={bestArrowColor}
                        allowDragging={trapStatus === "active"}
                        onPieceDrop={handleTrapDrop}
                      />
                    </div>
                  </div>

                  <aside className={styles.sideColumn}>
                    <div className={`panel ${styles.studyPanel}`}>
                      <label htmlFor="trap-select" className="section-label">
                        Trap line
                      </label>
                      <select
                        id="trap-select"
                        className="select"
                        value={activeTrapLine.id}
                        onChange={(e) => setSelectedTrapId(e.target.value)}
                      >
                        {trapLines.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.name}
                          </option>
                        ))}
                      </select>

                      <div className={styles.modeToggleRow}>
                        <button
                          type="button"
                          className={
                            trapMode === "spring"
                              ? "btn btn-primary btn-sm"
                              : "btn btn-secondary btn-sm"
                          }
                          onClick={() => setTrapMode("spring")}
                        >
                          Spring it
                        </button>
                        <button
                          type="button"
                          className={
                            trapMode === "avoid"
                              ? "btn btn-primary btn-sm"
                              : "btn btn-secondary btn-sm"
                          }
                          onClick={() => setTrapMode("avoid")}
                        >
                          Avoid it
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => resetTrapTrainer(activeTrapLine, trapMode)}
                        >
                          Reset
                        </button>
                      </div>

                      {activeTrapLine.trap?.strength && (
                        <div className={styles.unreviewedTag}>
                          <span className={styles.unreviewedDot} />
                          <span>
                            {activeTrapLine.trap.strength === "practical"
                              ? "practical trap: works against inaccurate play, not forced"
                              : "forced trap"}
                          </span>
                        </div>
                      )}

                      <p className={styles.bodyText}>
                        {trapFeedback || "Play on the board."}
                      </p>

                      {activeTrapLine.trap && (
                        <p className={`mono ${styles.muted}`}>
                          Sucker move: {activeTrapLine.moves[activeTrapLine.trap.sucker_ply - 1]} ·
                          Refutation: {activeTrapLine.trap.refutation_moves.join(" ")}
                        </p>
                      )}
                    </div>
                  </aside>
                </div>
              )
            )}

            {section === "drill" && activeDrillLine && (
              <div className={styles.boardWorkspace}>
                <div className={styles.boardColumn}>
                  <div className={styles.boardFrame}>
                    <ChessBoardView
                      id="openings-drill-board"
                      fen={drillCurrentFen}
                      orientation={activeDrillLine.side_to_benefit ?? courseDetail.side}
                      lastMoveUci={drillLastUci}
                      bestMoveArrowUci={null}
                      accentColor={bestArrowColor}
                      allowDragging={!drillCompleted}
                      onPieceDrop={handleDrillDrop}
                    />
                  </div>
                </div>

                <aside className={styles.sideColumn}>
                  <div className={`panel ${styles.studyPanel}`}>
                    <div className={styles.drillHeader}>
                      <div>
                        <span className="section-label">Line recall</span>
                        <h3>{activeDrillLine.name}</h3>
                      </div>
                      <span className={`mono ${styles.muted}`}>
                        {formatDueStatus(progressByLine[activeDrillLine.id])}
                      </span>
                    </div>

                    <label htmlFor="drill-line-select" className="section-label">
                      Line to practice
                    </label>
                    <select
                      id="drill-line-select"
                      className="select"
                      value={activeDrillLine.id}
                      onChange={(e) => {
                        const found =
                          drillableLines.find((l) => l.id === e.target.value) ??
                          activeDrillLine;
                        startDrillLine(found, drillableLines);
                      }}
                    >
                      {drillableLines.map((ln) => (
                        <option key={ln.id} value={ln.id}>
                          {ln.name} ({formatDueStatus(progressByLine[ln.id])})
                        </option>
                      ))}
                    </select>

                    <p className={`mono ${styles.lineText}`}>
                      {drillPlayedMoves.length > 0
                        ? formatLineText(drillPlayedMoves, 24)
                        : "Starting position"}
                    </p>

                    <p className={styles.bodyText}>{drillFeedback}</p>

                    <div className={styles.variationActions}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => startDrillLine(activeDrillLine, drillableLines)}
                      >
                        Restart line
                      </button>
                    </div>
                  </div>
                </aside>
              </div>
            )}
          </div>
        )
      ) : coursesLoading ? (
        <p className={styles.muted}>Loading Academy courses.</p>
      ) : coursesError ? (
        <p className={styles.errorText}>{coursesError}</p>
      ) : (
        <div className={styles.flow}>
          {renderCourseList(whiteCourses, "White repertoire")}
          {renderCourseList(blackCourses, "Black repertoire")}
        </div>
      )}
    </section>
  );
}
