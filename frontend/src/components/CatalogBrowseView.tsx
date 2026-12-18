import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  ApiError,
  type CatalogEntry,
  type SuggestedRepertoireResponse,
} from "../lib/api";
import { staggerStyle } from "../lib/motion";
import styles from "../pages/OpeningsPage.module.css";
import { SkeletonTable } from "./MotionPrimitives";

const CATALOG_TABS = [
  { id: "for_you", label: "For you" },
  { id: "white", label: "As White" },
  { id: "vs_e4", label: "Against 1.e4" },
  { id: "vs_d4", label: "Against 1.d4" },
  { id: "other", label: "Other" },
  { id: "gambits", label: "Gambits" },
  { id: "traps", label: "Traps" },
  { id: "all", label: "All" },
] as const;

interface CatalogBrowseViewProps {
  onSelectFamily: (familyId: string) => void;
  onSelectCourse: (courseId: string) => void;
}

function formatStatusLabel(entry: CatalogEntry): string {
  if (entry.course_status === "full_course") return "Full course";
  if (entry.course_status === "primer") return "Primer";
  return "Line only";
}

export function CatalogBrowseView({
  onSelectFamily,
  onSelectCourse,
}: CatalogBrowseViewProps) {
  const [subTab, setSubTab] = useState<string>("for_you");
  const [query, setQuery] = useState("");
  const [theory, setTheory] = useState("");
  const [style, setStyle] = useState("");
  const [level, setLevel] = useState("");
  const [scope, setScope] = useState<"" | "in_games" | "untried" | "has_course">("");
  const [sort, setSort] = useState<"fit" | "alpha" | "eco" | "games">("fit");

  const [suggestion, setSuggestion] = useState<SuggestedRepertoireResponse | null>(null);
  const [items, setItems] = useState<CatalogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [meta, setMeta] = useState<{
    rating_band: string;
    preferred_style: string;
    theory_tolerance: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getOpeningsSuggestion()
      .then((res) => {
        if (active) setSuggestion(res);
      })
      .catch(() => {
        // Non-blocking suggestion load.
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      api
        .getOpeningsCatalog({
          tab: subTab,
          q: query.trim() || undefined,
          theory: theory || undefined,
          style: style || undefined,
          level: level || undefined,
          in_games:
            scope === "in_games" ? true : scope === "untried" ? false : undefined,
          has_course: scope === "has_course" ? true : undefined,
          sort,
          limit: 300,
        })
        .then((res) => {
          if (!active) return;
          setItems(res.items);
          setTotal(res.total);
          setMeta({
            rating_band: res.rating_band,
            preferred_style: res.preferred_style,
            theory_tolerance: res.theory_tolerance,
          });
          setError(null);
        })
        .catch((err) => {
          if (!active) return;
          setError(
            err instanceof ApiError ? err.message : "Failed to load openings catalog."
          );
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 140);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [subTab, query, theory, style, level, scope, sort]);

  return (
    <div className={styles.flow}>
      <div className={styles.subTabBar} role="tablist" aria-label="Catalog categories">
        {CATALOG_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={subTab === t.id}
            className={
              subTab === t.id
                ? `${styles.filterPillBtn} ${styles.filterPillBtnActive}`
                : styles.filterPillBtn
            }
            onClick={() => {
              setSubTab(t.id);
              if (t.id === "all" && sort === "fit") {
                setSort("alpha");
              } else if (t.id === "for_you" && sort !== "fit") {
                setSort("fit");
              }
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {subTab === "for_you" && suggestion && (
        <section className={`${styles.repertoireSection} bp-fade-in`}>
          <div className={styles.sectionHeader}>
            <div>
              <span className="section-label">Suggested repertoire</span>
              <h2>Four-slot fit picks</h2>
            </div>
            <div className={styles.courseMeta}>
              <span className="mono">
                {suggestion.rating_band} ·{" "}
                {suggestion.preferred_style === "none"
                  ? "any style"
                  : suggestion.preferred_style}{" "}
                · {suggestion.theory_tolerance} theory
              </span>
              <Link to="/settings" className={styles.linkBtn}>
                Preferences
              </Link>
            </div>
          </div>

          <div className={styles.repertoireGrid}>
            {suggestion.slots.map((slot, idx) => (
              <div
                key={slot.slot}
                className={`${styles.slotCell} bp-stagger`}
                style={staggerStyle(idx)}
              >
                <span className="section-label">{slot.label}</span>
                {slot.main ? (
                  <>
                    <button
                      type="button"
                      className={styles.slotTitleBtn}
                      onClick={() => onSelectFamily(slot.main!.family_id)}
                    >
                      {slot.main.name}
                    </button>
                    <div className={`mono ${styles.slotMeta}`}>
                      <span>{slot.main.eco_range}</span>
                      <span>Fit {slot.main.fit_score.toFixed(0)}</span>
                    </div>
                    <p className={styles.slotReason}>{slot.main.reason}</p>
                    {slot.backup && (
                      <div className={styles.slotBackup}>
                        <span>Backup:</span>
                        <button
                          type="button"
                          className={styles.linkBtn}
                          onClick={() => onSelectFamily(slot.backup!.family_id)}
                        >
                          {slot.backup.name} ({slot.backup.fit_score.toFixed(0)})
                        </button>
                      </div>
                    )}
                  </>
                ) : (
                  <p className={styles.muted}>No candidate in slot.</p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className={styles.controlsRow}>
        <input
          type="search"
          className="input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search opening name, ECO (e.g. C50), or moves"
          aria-label="Search catalog"
        />

        <select
          className="select"
          aria-label="Filter by theory"
          value={theory}
          onChange={(e) => setTheory(e.target.value)}
        >
          <option value="">Theory: all</option>
          <option value="low">Theory: low</option>
          <option value="medium">Theory: medium</option>
          <option value="high">Theory: high</option>
        </select>

        <select
          className="select"
          aria-label="Filter by style"
          value={style}
          onChange={(e) => setStyle(e.target.value)}
        >
          <option value="">Style: all</option>
          <option value="solid">Style: solid</option>
          <option value="balanced">Style: balanced</option>
          <option value="sharp">Style: sharp</option>
        </select>

        <select
          className="select"
          aria-label="Filter by level"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
        >
          <option value="">Level: all</option>
          <option value="beginner">Level: beginner</option>
          <option value="intermediate">Level: intermediate</option>
          <option value="advanced">Level: advanced</option>
        </select>

        <select
          className="select"
          aria-label="Filter by games or course"
          value={scope}
          onChange={(e) =>
            setScope(
              e.target.value as "" | "in_games" | "untried" | "has_course"
            )
          }
        >
          <option value="">All entries</option>
          <option value="in_games">In my games</option>
          <option value="untried">Untried</option>
          <option value="has_course">Has full course</option>
        </select>

        <select
          className="select"
          aria-label="Sort catalog"
          value={sort}
          onChange={(e) =>
            setSort(e.target.value as "fit" | "alpha" | "eco" | "games")
          }
        >
          <option value="fit">Sort: Fit score</option>
          <option value="alpha">Sort: A-Z</option>
          <option value="eco">Sort: ECO volume</option>
          <option value="games">Sort: My games</option>
        </select>
      </div>

      <div className={styles.sectionHeader}>
        <span className="section-label">Catalog index</span>
        <span className={`mono ${styles.muted}`}>
          {total} {total === 1 ? "family" : "families"}
          {meta ? ` · ${meta.rating_band}` : ""}
        </span>
      </div>

      {loading ? (
        <SkeletonTable rows={6} />
      ) : error ? (
        <p className={`${styles.errorText} bp-slide-down`}>{error}</p>
      ) : items.length === 0 ? (
        <div className={`panel ${styles.emptyCard} bp-slide-up`}>
          <h2>No matching openings</h2>
          <p className={styles.bodyText}>
            Clear a filter or change your search query to inspect the full ECO catalog.
          </p>
        </div>
      ) : (
        <div key={`${subTab}-${sort}-${scope}-${theory}-${style}-${level}`} className={`${styles.catalogList} bp-fade-in`}>
          {items.map((entry, idx) => (
            <div
              key={entry.family_id}
              className={`${styles.catalogRow} bp-stagger`}
              style={staggerStyle(idx)}
            >
              <div className={styles.catalogRowMain}>
                <div className={styles.catalogTitleLine}>
                  <button
                    type="button"
                    className={styles.courseTitleBtn}
                    onClick={() => onSelectFamily(entry.family_id)}
                  >
                    {entry.name}
                  </button>
                  <span className={`mono ${styles.catalogMonoLine}`}>
                    {entry.eco_range}
                  </span>
                </div>

                <div className={`mono ${styles.catalogMonoLine}`}>
                  {entry.entry_pgn}
                </div>

                <div className={styles.tagLine}>
                  <span className={styles.dotTag}>
                    <span className={`${styles.dotMarker} ${styles.dotAccent}`} />
                    <span>chooser: {entry.chooser}</span>
                  </span>
                  <span className={styles.dotTag}>
                    <span className={styles.dotMarker} />
                    <span>{entry.theory} theory</span>
                  </span>
                  <span className={styles.dotTag}>
                    <span className={styles.dotMarker} />
                    <span>{entry.style}</span>
                  </span>
                  <span className={styles.dotTag}>
                    <span className={styles.dotMarker} />
                    <span>{entry.level}</span>
                  </span>
                  <span className={`mono ${styles.dotTag}`}>
                    {entry.line_count} lines
                  </span>
                  {entry.rare && (
                    <span className={styles.dotTag}>
                      <span className={styles.dotMarker} />
                      <span>rare</span>
                    </span>
                  )}
                  {entry.games_in_family > 0 && (
                    <span className={`mono ${styles.dotTag}`}>
                      {entry.played_games} played · {entry.faced_games} faced ·{" "}
                      {entry.score_pct.toFixed(0)}%
                    </span>
                  )}
                </div>

                <p className={styles.catalogReason}>{entry.reason}</p>
              </div>

              <div className={styles.catalogRowRight}>
                <span className={styles.fitNumber}>
                  {entry.fit_score.toFixed(0)}
                </span>
                {entry.role_label && (
                  <span className={styles.roleLabel}>{entry.role_label}</span>
                )}
                <span className={`mono ${styles.statusLabel}`}>
                  {formatStatusLabel(entry)}
                </span>
                {entry.course_ids.length > 0 && (
                  <button
                    type="button"
                    className={styles.linkBtn}
                    onClick={() => onSelectCourse(entry.course_ids[0])}
                  >
                    Open course
                  </button>
                )}
                <Link
                  to={`/practice?family=${encodeURIComponent(entry.family_id)}`}
                  className={styles.linkBtn}
                >
                  Practice
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
