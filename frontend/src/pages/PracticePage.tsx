import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PracticeGameView } from "../components/PracticeGameView";
import { OpponentStrengthSelector } from "../components/OpponentStrengthSelector";
import {
  SkeletonTable,
  SkeletonWorkspace,
  SpinnerIcon,
} from "../components/MotionPrimitives";
import { staggerStyle } from "../lib/motion";
import {
  api,
  ApiError,
  type CatalogEntry,
  type PracticeDifficulty,
  type PracticeHistoryResponse,
  type PracticeRecommendationsResponse,
  type PracticeSession,
  type PracticeVariation,
} from "../lib/api";
import type { ThemeMode } from "../lib/theme";
import styles from "./PracticePage.module.css";

interface PracticePageProps {
  theme: ThemeMode;
}

export function PracticePage({ theme }: PracticePageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const sessionParam = searchParams.get("session");
  const familyParam = searchParams.get("family");
  const variationParam = searchParams.get("variation");

  const [difficulties, setDifficulties] = useState<PracticeDifficulty[]>([]);
  const [recommendations, setRecommendations] =
    useState<PracticeRecommendationsResponse | null>(null);
  const [history, setHistory] = useState<PracticeHistoryResponse | null>(null);

  // Catalog filter state (reuses /api/openings/catalog)
  const [catalog, setCatalog] = useState<CatalogEntry[]>([]);
  const [catalogTotal, setCatalogTotal] = useState(0);
  const [query, setQuery] = useState("");
  const [ecoPrefix, setEcoPrefix] = useState("");
  const [levelFilter, setLevelFilter] = useState("");
  const [chooserFilter, setChooserFilter] = useState("");
  const [catalogLoading, setCatalogLoading] = useState(true);

  // Configuration state
  const [selectedFamilyId, setSelectedFamilyId] = useState<string>(
    familyParam || "italian-game"
  );
  const [variations, setVariations] = useState<PracticeVariation[]>([]);
  const [variationsLoading, setVariationsLoading] = useState(false);
  const [variationMode, setVariationMode] = useState<"specific" | "random" | "all">(
    "specific"
  );
  const [selectedVariationId, setSelectedVariationId] = useState<string>(
    variationParam || ""
  );
  const [userSide, setUserSide] = useState<"white" | "black" | "random">("white");
  const [difficulty, setDifficulty] = useState<string>("club");
  const [customElo, setCustomElo] = useState<number | null>(null);
  const [mode, setMode] = useState<"guided" | "challenge">("guided");
  const [startingGame, setStartingGame] = useState(false);
  const [configError, setConfigError] = useState<string | null>(null);
  const lastDefaultSideFamilyRef = useRef<string | null>(null);
  const loadedDefaultsRef = useRef(false);

  // Active game session state
  const [activeSession, setActiveSession] = useState<PracticeSession | null>(null);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);

  useEffect(() => {
    if (familyParam) {
      setSelectedFamilyId(familyParam);
    }
    if (variationParam) {
      setVariationMode("specific");
      setSelectedVariationId(variationParam);
    }
  }, [familyParam, variationParam]);

  useEffect(() => {
    Promise.all([
      api.getPracticeDifficulties().catch(() => []),
      api.getPracticeRecommendations(6).catch(() => null),
      api.getPracticeHistory().catch(() => null),
      api.getSettings().catch(() => null),
    ]).then(([diffs, recs, hist, userSettings]) => {
      setDifficulties(diffs);
      if (recs) setRecommendations(recs);
      if (hist) setHistory(hist);
      if (userSettings && !loadedDefaultsRef.current) {
        loadedDefaultsRef.current = true;
        if (userSettings.default_practice_difficulty) {
          setDifficulty(userSettings.default_practice_difficulty);
        }
        setCustomElo(userSettings.default_practice_elo ?? null);
      }
    });
  }, [sessionParam]);

  useEffect(() => {
    if (!sessionParam) {
      setActiveSession(null);
      setSessionError(null);
      return;
    }
    const idNum = Number(sessionParam);
    if (!Number.isFinite(idNum) || idNum <= 0) {
      setSessionError("Invalid practice session ID.");
      return;
    }
    let active = true;
    setSessionLoading(true);
    api
      .getPracticeSession(idNum)
      .then((sess) => {
        if (!active) return;
        setActiveSession(sess);
        setSessionError(null);
      })
      .catch((err) => {
        if (!active) return;
        setActiveSession(null);
        setSessionError(
          err instanceof ApiError ? err.message : "Failed to load practice session."
        );
      })
      .finally(() => {
        if (active) setSessionLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sessionParam]);

  useEffect(() => {
    let active = true;
    setCatalogLoading(true);
    const timer = window.setTimeout(() => {
      api
        .getOpeningsCatalog({
          tab: chooserFilter === "white" ? "white" : "for_you",
          q: query.trim() || undefined,
          level: levelFilter || undefined,
          sort: "fit",
          limit: 500,
        })
        .then((res) => {
          if (!active) return;
          let rows = res.items;
          if (ecoPrefix) {
            const pfx = ecoPrefix.toUpperCase();
            rows = rows.filter(
              (r) =>
                r.eco_range.startsWith(pfx) ||
                r.eco_codes.some((c) => c.startsWith(pfx))
            );
          }
          if (chooserFilter === "black") {
            rows = rows.filter((r) => r.chooser === "black");
          }
          setCatalog(rows);
          setCatalogTotal(rows.length);
        })
        .catch(() => {
          // Leave list empty on error.
        })
        .finally(() => {
          if (active) setCatalogLoading(false);
        });
    }, 120);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [query, ecoPrefix, levelFilter, chooserFilter]);

  useEffect(() => {
    if (!selectedFamilyId) return;
    let active = true;
    setVariationsLoading(true);
    api
      .getPracticeVariations(selectedFamilyId)
      .then((rows) => {
        if (!active) return;
        setVariations(rows);
        if (rows.length > 0 && !rows.some((r) => r.id === selectedVariationId)) {
          setSelectedVariationId(rows[0].id);
        }
      })
      .catch(() => {
        if (active) setVariations([]);
      })
      .finally(() => {
        if (active) setVariationsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedFamilyId]);

  useEffect(() => {
    const catRow = catalog.find((c) => c.family_id === selectedFamilyId);
    if (catRow && lastDefaultSideFamilyRef.current !== selectedFamilyId) {
      lastDefaultSideFamilyRef.current = selectedFamilyId;
      setUserSide(catRow.chooser);
    }
  }, [selectedFamilyId, catalog]);

  function selectFamilyForPractice(familyId: string, preferredSide?: "white" | "black") {
    setSelectedFamilyId(familyId);
    setSelectedVariationId("");
    if (preferredSide) {
      lastDefaultSideFamilyRef.current = familyId;
      setUserSide(preferredSide);
    }
    setConfigError(null);
  }

  async function handleStartSession() {
    if (!selectedFamilyId) return;
    const eloMin = difficulties[0]?.elo_min ?? 1320;
    const eloMax = difficulties[0]?.elo_max ?? 3190;
    if (customElo !== null && (customElo < eloMin || customElo > eloMax)) {
      setConfigError(
        `Custom ELO ${customElo} is outside Stockfish's supported range (${eloMin}–${eloMax}).`
      );
      return;
    }
    setStartingGame(true);
    setConfigError(null);
    try {
      const created = await api.createPracticeSession({
        family_id: selectedFamilyId,
        variation_mode: variationMode,
        variation_id: variationMode === "specific" ? selectedVariationId || null : null,
        user_side: userSide,
        difficulty,
        opponent_elo: customElo,
        mode,
      });
      // Persist last selected opponent strength in user settings (best-effort)
      void api
        .updateSettings({
          default_practice_difficulty: difficulty,
          default_practice_elo: customElo,
        })
        .catch(() => {});
      setActiveSession(created);
      const next = new URLSearchParams();
      next.set("session", String(created.id));
      setSearchParams(next);
    } catch (err) {
      setConfigError(
        err instanceof ApiError ? err.message : "Could not start practice session."
      );
    } finally {
      setStartingGame(false);
    }
  }

  function openExistingSession(id: number) {
    const next = new URLSearchParams();
    next.set("session", String(id));
    setSearchParams(next);
  }

  function exitSession() {
    setActiveSession(null);
    const next = new URLSearchParams();
    if (selectedFamilyId) next.set("family", selectedFamilyId);
    setSearchParams(next);
  }

  const selectedCatalogEntry = catalog.find((c) => c.family_id === selectedFamilyId) ?? null;

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Full-Game Training</span>
          <h1>Opening Practice</h1>
          <p className={styles.subtitle}>
            Play exact predefined ECO lines against forced book replies, then continue
            the full game seamlessly against Stockfish.
          </p>
        </div>
      </header>

      {sessionParam ? (
        sessionLoading ? (
          <SkeletonWorkspace />
        ) : sessionError || !activeSession ? (
          <div className={`${styles.errorBanner} bp-slide-down`}>
            <span>{sessionError || "Session not found."}</span>
            <div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={exitSession}
              >
                Back to Practice setup
              </button>
            </div>
          </div>
        ) : (
          <PracticeGameView
            initialSession={activeSession}
            theme={theme}
            difficulties={difficulties}
            onSessionChange={(updated) => {
              setActiveSession(updated);
              if (String(updated.id) !== sessionParam) {
                openExistingSession(updated.id);
              }
            }}
            onExitToHub={exitSession}
          />
        )
      ) : (
        <div className={styles.hubGrid}>
          <div className={styles.leftFlow}>
            {recommendations && (
              <section className={styles.section} style={{ borderTop: "none", paddingTop: 0 }}>
                <div className={styles.sectionHeader}>
                  <div>
                    <span className="section-label">Recommended from your games</span>
                    <h2>Personalized practice targets</h2>
                  </div>
                </div>
                {!recommendations.has_game_history ||
                recommendations.recommendations.length === 0 ? (
                  <p className={styles.muted}>
                    No stored games available yet. Sync games from Chess.com or import PGNs
                    to surface recommendations grounded in your results.
                  </p>
                ) : (
                  <div className={styles.catalogList}>
                    {recommendations.recommendations.map((rec, idx) => (
                      <div
                        key={rec.family_id}
                        className={`${styles.catalogRow} bp-stagger`}
                        style={staggerStyle(idx)}
                      >
                        <div className={styles.catalogMain}>
                          <button
                            type="button"
                            className={styles.catalogTitle}
                            onClick={() =>
                              selectFamilyForPractice(
                                rec.family_id,
                                rec.chooser as "white" | "black"
                              )
                            }
                          >
                            {rec.name}
                          </button>
                          <div className={styles.tagLine}>
                            <span className="mono">{rec.eco_range}</span>
                            <span>{rec.level}</span>
                            <span>{rec.games_in_family} games</span>
                            <span>{rec.score_pct.toFixed(0)}% score</span>
                            <span>{rec.practice_sessions_count} sessions</span>
                          </div>
                          <p className={styles.muted}>{rec.reason}</p>
                        </div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() =>
                            selectFamilyForPractice(
                              rec.family_id,
                              rec.chooser as "white" | "black"
                            )
                          }
                        >
                          Practice
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            <section className={styles.section}>
              <div className={styles.sectionHeader}>
                <div>
                  <span className="section-label">Openings catalog</span>
                  <h2>Select opening to practice</h2>
                </div>
                <span className={`mono ${styles.muted}`}>{catalogTotal} entries</span>
              </div>

              <div className={styles.controlsRow}>
                <input
                  type="search"
                  className="input"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter by opening name or ECO"
                  aria-label="Search practice catalog"
                />
                <select
                  className="select"
                  aria-label="ECO volume filter"
                  value={ecoPrefix}
                  onChange={(e) => setEcoPrefix(e.target.value)}
                >
                  <option value="">ECO: All</option>
                  <option value="A">ECO A (Flank)</option>
                  <option value="B">ECO B (Semi-open)</option>
                  <option value="C">ECO C (Open / French)</option>
                  <option value="D">ECO D (Closed 1.d4)</option>
                  <option value="E">ECO E (Indian)</option>
                </select>
                <select
                  className="select"
                  aria-label="Difficulty filter"
                  value={levelFilter}
                  onChange={(e) => setLevelFilter(e.target.value)}
                >
                  <option value="">Difficulty: All</option>
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
                <select
                  className="select"
                  aria-label="Side chooser filter"
                  value={chooserFilter}
                  onChange={(e) => setChooserFilter(e.target.value)}
                >
                  <option value="">Side: All</option>
                  <option value="white">As White</option>
                  <option value="black">As Black</option>
                </select>
              </div>

              {catalogLoading ? (
                <SkeletonTable rows={5} />
              ) : (
                <div className={styles.catalogList}>
                  {catalog.slice(0, 80).map((entry, idx) => {
                    const isSelected = entry.family_id === selectedFamilyId;
                    return (
                      <div
                        key={entry.family_id}
                        className={`${
                          isSelected
                            ? `${styles.catalogRow} ${styles.catalogRowActive}`
                            : styles.catalogRow
                        } bp-stagger`}
                        style={staggerStyle(idx)}
                      >
                        <div className={styles.catalogMain}>
                          <button
                            type="button"
                            className={styles.catalogTitle}
                            onClick={() =>
                              selectFamilyForPractice(entry.family_id, entry.chooser)
                            }
                          >
                            {entry.name}
                          </button>
                          <div className={styles.tagLine}>
                            <span className="mono">{entry.eco_range}</span>
                            <span className={styles.dotTag}>
                              <span className={`${styles.dotMarker} ${styles.dotAccent}`} />
                              <span>{entry.level}</span>
                            </span>
                            <span>{entry.style}</span>
                            <span>{entry.theory} theory</span>
                            <span className="mono">{entry.line_count} variations</span>
                          </div>
                        </div>
                        <button
                          type="button"
                          className={
                            isSelected ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"
                          }
                          onClick={() =>
                            selectFamilyForPractice(entry.family_id, entry.chooser)
                          }
                        >
                          {isSelected ? "Selected" : "Practice"}
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {history && history.recently_practiced.length > 0 && (
              <section className={styles.section}>
                <span className="section-label">Recently practiced</span>
                <div className={styles.toggleRow}>
                  {history.recently_practiced.map((rp) => (
                    <button
                      key={rp.family_id}
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => selectFamilyForPractice(rp.family_id)}
                    >
                      {rp.name} ({rp.eco_range})
                    </button>
                  ))}
                </div>
              </section>
            )}

            {history && history.sessions.length > 0 && (
              <section className={styles.section}>
                <div className={styles.sectionHeader}>
                  <div>
                    <span className="section-label">History</span>
                    <h2>Practice sessions</h2>
                  </div>
                  <span className={`mono ${styles.muted}`}>
                    {history.sessions.length} recorded
                  </span>
                </div>
                <div className={styles.tableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Opening</th>
                        <th>Variation</th>
                        <th>Side</th>
                        <th>Level</th>
                        <th>Opening OK</th>
                        <th>Result</th>
                        <th className={styles.numCol}>Plies</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {history.sessions.map((s) => (
                        <tr key={s.id}>
                          <td>
                            <Link
                              to={`/openings?family=${encodeURIComponent(s.family_id)}`}
                              className={styles.linkBtn}
                            >
                              {s.opening_name}
                            </Link>
                          </td>
                          <td className={styles.muted}>{s.variation_name}</td>
                          <td>{s.user_side}</td>
                          <td className="mono">{s.opponent_elo ? `${s.opponent_elo}` : s.difficulty}</td>
                          <td>{s.opening_completed ? "Yes" : "No"}</td>
                          <td>{s.result || s.status}</td>
                          <td className={`mono ${styles.numCol}`}>{s.total_plies}</td>
                          <td>
                            <button
                              type="button"
                              className={styles.linkBtn}
                              onClick={() => openExistingSession(s.id)}
                            >
                              {s.status === "completed" ? "Report" : "Resume"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </div>

          <aside className={styles.rightConfigCol}>
            <div className={`panel ${styles.configPanel} bp-fade-in`}>
              <span className="section-label">Practice setup</span>
              <h2>{selectedCatalogEntry?.name || selectedFamilyId}</h2>
              {selectedCatalogEntry && (
                <p className={`mono ${styles.muted}`}>
                  {selectedCatalogEntry.eco_range} · {selectedCatalogEntry.entry_pgn}
                </p>
              )}

              <div className={styles.field}>
                <span className={styles.fieldLabel}>Variation selection</span>
                <div className={styles.toggleRow}>
                  {(
                    [
                      ["specific", "Specific line"],
                      ["random", "Random variation"],
                      ["all", "All variations"],
                    ] as const
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      type="button"
                      className={
                        variationMode === val
                          ? "btn btn-primary btn-sm"
                          : "btn btn-secondary btn-sm"
                      }
                      onClick={() => setVariationMode(val)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {variationMode === "specific" && (
                <div className={styles.field}>
                  <label htmlFor="practice-variation" className={styles.fieldLabel}>
                    Variation ({variations.length} legal lines)
                  </label>
                  <select
                    id="practice-variation"
                    className="select"
                    disabled={variationsLoading || variations.length === 0}
                    value={selectedVariationId}
                    onChange={(e) => setSelectedVariationId(e.target.value)}
                  >
                    {variations.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.eco_code ? `[${v.eco_code}] ` : ""}
                        {v.name} ({v.ply_count} plies)
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className={styles.field}>
                <span className={styles.fieldLabel}>Playing side</span>
                <div className={styles.toggleRow}>
                  {(["white", "black", "random"] as const).map((side) => (
                    <button
                      key={side}
                      type="button"
                      className={
                        userSide === side
                          ? "btn btn-primary btn-sm"
                          : "btn btn-secondary btn-sm"
                      }
                      onClick={() => setUserSide(side)}
                    >
                      {side === "white"
                        ? "White"
                        : side === "black"
                          ? "Black"
                          : "Randomize"}
                    </button>
                  ))}
                </div>
              </div>

              <div className={styles.field}>
                <span className={styles.fieldLabel}>Computer opponent strength</span>
                <OpponentStrengthSelector
                  idPrefix="practice-setup"
                  difficulties={difficulties}
                  difficulty={difficulty}
                  customElo={customElo}
                  onChange={(nextDiff, nextElo) => {
                    setDifficulty(nextDiff);
                    setCustomElo(nextElo);
                    setConfigError(null);
                  }}
                />
                <span className={styles.muted}>
                  Applies after any forced opening variation moves finish.
                </span>
              </div>

              <div className={styles.field}>
                <span className={styles.fieldLabel}>Practice mode</span>
                <div className={styles.toggleRow}>
                  <button
                    type="button"
                    className={
                      mode === "guided"
                        ? "btn btn-primary btn-sm"
                        : "btn btn-secondary btn-sm"
                    }
                    onClick={() => setMode("guided")}
                  >
                    Guided
                  </button>
                  <button
                    type="button"
                    className={
                      mode === "challenge"
                        ? "btn btn-primary btn-sm"
                        : "btn btn-secondary btn-sm"
                    }
                    onClick={() => setMode("challenge")}
                  >
                    Challenge
                  </button>
                </div>
                <span className={styles.muted}>
                  {mode === "guided"
                    ? "Shows expected opening moves and notes while playing."
                    : "Hides opening continuations to test your memory."}
                </span>
              </div>

              {configError && <div className={`${styles.errorBanner} bp-slide-down`}>{configError}</div>}

              <button
                type="button"
                className="btn btn-primary"
                disabled={startingGame || !selectedFamilyId}
                onClick={handleStartSession}
              >
                {startingGame && <SpinnerIcon />}
                <span>{startingGame ? "Starting game..." : "Start practice game"}</span>
              </button>
            </div>
          </aside>
        </div>
      )}
    </section>
  );
}
