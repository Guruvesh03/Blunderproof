import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  ApiError,
  type CatalogDetailResponse,
  type CatalogPrimerResponse,
  type CatalogTreeResponse,
  type OpeningProgressItem,
} from "../lib/api";
import type { ThemeMode } from "../lib/theme";
import { CatalogExplorer } from "./CatalogExplorer";
import {
  CountUpValue,
  SkeletonAnalytics,
  SpinnerIcon,
} from "./MotionPrimitives";
import styles from "../pages/OpeningsPage.module.css";

interface CatalogFamilyDetailProps {
  familyId: string;
  theme: ThemeMode;
  progressByLine: Record<string, OpeningProgressItem>;
  onProgressUpdated: () => Promise<void>;
  onBack: () => void;
  onOpenCourse: (courseId: string, initialSection?: "overview" | "learn" | "variations" | "traps" | "drill") => void;
}

type FamilySubTab = "overview" | "explorer" | "games";

export function CatalogFamilyDetail({
  familyId,
  theme,
  progressByLine,
  onProgressUpdated,
  onBack,
  onOpenCourse,
}: CatalogFamilyDetailProps) {
  const [subTab, setSubTab] = useState<FamilySubTab>("overview");
  const [detail, setDetail] = useState<CatalogDetailResponse | null>(null);
  const [tree, setTree] = useState<CatalogTreeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [primerLoading, setPrimerLoading] = useState(false);
  const [primerNotice, setPrimerNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setSubTab("overview");
    setPrimerNotice(null);

    Promise.all([
      api.getCatalogFamilyDetail(familyId),
      api.getCatalogFamilyTree(familyId),
    ])
      .then(([detailRes, treeRes]) => {
        if (!active) return;
        setDetail(detailRes);
        setTree(treeRes);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setDetail(null);
        setTree(null);
        setError(
          err instanceof ApiError ? err.message : "Failed to load opening family."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [familyId]);

  async function handleGeneratePrimer(force = false) {
    setPrimerLoading(true);
    setPrimerNotice(null);
    try {
      const primerRes: CatalogPrimerResponse = await api.generateCatalogPrimer(
        familyId,
        force
      );
      if (primerRes.status === "ok") {
        setDetail((prev) =>
          prev
            ? {
                ...prev,
                primer: primerRes,
                entry: {
                  ...prev.entry,
                  primer_status: primerRes.primer_status as "none" | "draft" | "reviewed",
                  course_status:
                    prev.entry.course_ids.length > 0 ? "full_course" : "primer",
                },
              }
            : prev
        );
      } else {
        setPrimerNotice(
          primerRes.message ||
            "No LLM provider configured. Showing ECO lines and variation explorer."
        );
      }
    } catch (err) {
      setPrimerNotice(
        err instanceof ApiError ? err.message : "Failed to generate primer."
      );
    } finally {
      setPrimerLoading(false);
    }
  }

  if (loading) {
    return <SkeletonAnalytics />;
  }

  if (error || !detail) {
    return (
      <div className={`panel ${styles.emptyCard} bp-slide-up`}>
        <p className={styles.errorText}>{error || "Opening family not found."}</p>
        <div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onBack}
          >
            Back to Catalog
          </button>
        </div>
      </div>
    );
  }

  const { entry, stats, games, courses, primer } = detail;
  const primaryCourse = courses[0] ?? null;

  return (
    <div className={`${styles.courseDetail} bp-fade-in`}>
      <div className={styles.courseHeader}>
        <button type="button" className={styles.backLink} onClick={onBack}>
          ← Catalog
        </button>

        <div className={styles.courseHeadlineRow}>
          <h2>{entry.name}</h2>
          <span className={`mono ${styles.ecoCode}`}>{entry.eco_range}</span>
          <span className={`mono ${styles.statusLabel}`}>Fit {entry.fit_score.toFixed(0)}</span>
          {entry.role_label && (
            <span className={styles.roleLabel}>{entry.role_label}</span>
          )}
          <Link
            to={`/practice?family=${encodeURIComponent(entry.family_id)}`}
            className="btn btn-primary btn-sm"
          >
            Practice this opening
          </Link>
        </div>

        <div className={styles.courseMeta}>
          <span className="mono">{entry.entry_pgn}</span>
          <span>chooser: {entry.chooser}</span>
          <span>{entry.theory} theory</span>
          <span>{entry.style}</span>
          <span>{entry.level}</span>
          <span className="mono">{entry.line_count} ECO lines</span>
        </div>

        <p className={styles.catalogReason}>{entry.reason}</p>
      </div>

      <div className={styles.subTabs} role="tablist" aria-label="Opening family views">
        <button
          type="button"
          role="tab"
          aria-selected={subTab === "overview"}
          className={
            subTab === "overview"
              ? `${styles.subTab} ${styles.subTabActive}`
              : styles.subTab
          }
          onClick={() => setSubTab("overview")}
        >
          Overview
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={subTab === "explorer"}
          className={
            subTab === "explorer"
              ? `${styles.subTab} ${styles.subTabActive}`
              : styles.subTab
          }
          onClick={() => setSubTab("explorer")}
        >
          Explorer ({tree?.total_lines ?? entry.line_count})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={subTab === "games"}
          className={
            subTab === "games"
              ? `${styles.subTab} ${styles.subTabActive}`
              : styles.subTab
          }
          onClick={() => setSubTab("games")}
        >
          Your games ({stats.total_games})
        </button>
        {primaryCourse && (
          <>
            <button
              type="button"
              className={styles.subTab}
              onClick={() => onOpenCourse(primaryCourse.id, "traps")}
            >
              Traps
            </button>
            <button
              type="button"
              className={styles.subTab}
              onClick={() => onOpenCourse(primaryCourse.id, "drill")}
            >
              Course Drill
            </button>
          </>
        )}
      </div>

      {subTab === "overview" && (
        <div className={`${styles.overviewFlow} bp-fade-in`}>
          {primaryCourse && (
            <div className={`panel ${styles.primerPanel}`}>
              <div className={styles.primerHeader}>
                <div>
                  <span className="section-label">Full course</span>
                  <h3>{primaryCourse.title}</h3>
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onOpenCourse(primaryCourse.id, "learn")}
                >
                  Open full course
                </button>
              </div>
              <p className={styles.leadText}>{primaryCourse.summary}</p>
              <div className={styles.twoCol}>
                <div className={styles.listSection}>
                  <span className="section-label">Key ideas</span>
                  <ul className={styles.plainList}>
                    {primaryCourse.ideas.map((idea, i) => (
                      <li key={i}>{idea}</li>
                    ))}
                  </ul>
                </div>
                <div className={styles.listSection}>
                  <span className="section-label">Typical plans</span>
                  <ul className={styles.plainList}>
                    {primaryCourse.plans.map((plan, i) => (
                      <li key={i}>{plan}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}

          <div className={`panel ${styles.primerPanel}`}>
            <div className={styles.primerHeader}>
              <div className={styles.courseTitleLine}>
                <span className="section-label">Coach primer</span>
                {primer.status === "ok" && !primer.reviewed && (
                  <span className={styles.unreviewedTag}>
                    <span className={styles.unreviewedDot} />
                    <span>AI draft, unreviewed</span>
                  </span>
                )}
              </div>
              <button
                type="button"
                className={
                  primer.status === "ok"
                    ? "btn btn-secondary btn-sm"
                    : "btn btn-primary btn-sm"
                }
                disabled={primerLoading}
                onClick={() => handleGeneratePrimer(primer.status === "ok")}
              >
                {primerLoading && <SpinnerIcon size={12} />}
                <span>
                  {primerLoading
                    ? "Generating..."
                    : primer.status === "ok"
                      ? "Regenerate primer"
                      : "Generate primer"}
                </span>
              </button>
            </div>

            {primerNotice && <p className={`${styles.muted} bp-slide-down`}>{primerNotice}</p>}

            {primer.status === "ok" ? (
              <div className="bp-fade-in">
                <div className={styles.twoCol}>
                  <div className={styles.listSection}>
                    <span className="section-label">Ideas</span>
                    <ul className={styles.plainList}>
                      {primer.ideas.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div className={styles.listSection}>
                    <span className="section-label">Plans</span>
                    <ul className={styles.plainList}>
                      {primer.plans.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                {primer.structures.length > 0 && (
                  <div className={styles.listSection}>
                    <span className="section-label">Structures</span>
                    <ul className={styles.plainList}>
                      {primer.structures.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {primer.mistakes.length > 0 && (
                  <div className={styles.listSection}>
                    <span className="section-label">Common mistakes</span>
                    <ul className={styles.plainList}>
                      {primer.mistakes.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {primer.traps.length > 0 && (
                  <div className={styles.listSection}>
                    <span className="section-label">Verified traps</span>
                    <div className={styles.structuresList}>
                      {primer.traps.map((trap, i) => (
                        <div key={i} className={styles.structureRow}>
                          <strong>{trap.name}</strong>
                          <span className={`mono ${styles.catalogMonoLine}`}>
                            {trap.moves.join(" ")}
                          </span>
                          <p className={styles.muted}>{trap.explanation}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <p className={styles.muted}>
                No cached primer yet. Click Generate primer to draft key ideas, plans,
                structures, and Stockfish-verified traps, or switch to Explorer to study
                all ECO variations on the board.
              </p>
            )}
          </div>
        </div>
      )}

      {subTab === "explorer" && tree && (
        <CatalogExplorer
          tree={tree}
          theme={theme}
          progressByLine={progressByLine}
          onProgressUpdated={onProgressUpdated}
        />
      )}

      {subTab === "games" && (
        <div className={`${styles.flow} bp-fade-in`}>
          <div className={styles.statsStrip}>
            <div className={styles.statCell}>
              <span className="section-label">Total games</span>
              <span className={styles.statNum}>
                <CountUpValue value={stats.total_games} />
              </span>
            </div>
            <div className={styles.statCell}>
              <span className="section-label">Played ({entry.chooser})</span>
              <span className={styles.statNum}>
                <CountUpValue value={stats.played_games} />
              </span>
            </div>
            <div className={styles.statCell}>
              <span className="section-label">Faced</span>
              <span className={styles.statNum}>
                <CountUpValue value={stats.faced_games} />
              </span>
            </div>
            <div className={styles.statCell}>
              <span className="section-label">Score</span>
              <span className={styles.statNum}>
                {stats.total_games > 0 ? (
                  <CountUpValue value={stats.score_pct} suffix="%" />
                ) : (
                  "—"
                )}
              </span>
            </div>
            <div className={styles.statCell}>
              <span className="section-label">Error rate</span>
              <span className={styles.statNum}>
                {stats.error_rate_pct !== null ? (
                  <CountUpValue value={stats.error_rate_pct} decimals={1} suffix="%" />
                ) : (
                  "—"
                )}
              </span>
            </div>
          </div>

          {games.length === 0 ? (
            <p className={styles.muted}>No stored games match this opening family yet.</p>
          ) : (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Color</th>
                    <th>Opponent</th>
                    <th>Variation</th>
                    <th>Result</th>
                    <th className={styles.numCol}>Accuracy</th>
                    <th>Review</th>
                  </tr>
                </thead>
                <tbody>
                  {games.map((g) => (
                    <tr key={g.id}>
                      <td className={styles.capText}>{g.my_color || "—"}</td>
                      <td>{g.opponent_username || "Unknown"}</td>
                      <td className={styles.repliesCell}>{g.opening_name || entry.name}</td>
                      <td className={styles.capText}>{g.result || "—"}</td>
                      <td className={`mono ${styles.numCol}`}>
                        {g.accuracy_me !== null ? `${g.accuracy_me.toFixed(1)}%` : "—"}
                      </td>
                      <td>
                        <Link to={`/games/${g.id}`} className={styles.linkBtn}>
                          Review
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
