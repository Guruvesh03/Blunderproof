import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  CountUpValue,
  SkeletonAnalytics,
} from "../components/MotionPrimitives";
import {
  api,
  ApiError,
  type AccuracyTrendPoint,
  type FocusResponse,
  type PatternsStatsResponse,
} from "../lib/api";
import { staggerStyle, useReducedMotion } from "../lib/motion";
import styles from "./PatternsPage.module.css";

const CATEGORY_LABELS: Record<string, string> = {
  missed_mate: "Missed mate",
  hung_piece: "Hung piece",
  ignored_threat: "Ignored threat",
  missed_capture: "Missed capture",
  walked_into_tactic: "Walked into tactic",
  back_rank: "Back rank weakness",
  king_safety: "King safety",
  other: "Positional / other",
};

function formatCategory(cat: string | null): string {
  if (!cat) return "Unclassified";
  return CATEGORY_LABELS[cat] ?? cat.replace(/_/g, " ");
}

function formatAvgSeconds(ms: number | null): string {
  if (ms === null || ms === undefined) return "—";
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatDateShort(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

interface TrendDatum {
  index: number;
  gameId: number;
  label: string;
  opening: string;
  accuracy: number;
  errors: number;
  result: string;
}

interface TrendTooltipProps {
  active?: boolean;
  payload?: Array<{ payload: TrendDatum }>;
}

function TrendTooltip({ active, payload }: TrendTooltipProps) {
  if (!active || !payload?.length) return null;
  const pt = payload[0].payload;
  return (
    <div className={styles.tooltip}>
      <span className="mono">
        {pt.label} · {pt.accuracy.toFixed(1)}%
      </span>
      <span className={styles.tooltipMuted}>
        {pt.opening} ({pt.result}, {pt.errors} errors)
      </span>
    </div>
  );
}

export function PatternsPage() {
  const reducedMotion = useReducedMotion();
  const [lastN, setLastN] = useState(20);
  const [patterns, setPatterns] = useState<PatternsStatsResponse | null>(null);
  const [focus, setFocus] = useState<FocusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([api.getPatternsStats(lastN), api.getFocus(lastN)])
      .then(([patternsData, focusData]) => {
        if (!active) return;
        setPatterns(patternsData);
        setFocus(focusData);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load pattern analytics."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [lastN]);

  const maxCategoryLoss = useMemo(() => {
    if (!patterns?.blunder_categories.length) return 1;
    return Math.max(
      1,
      ...patterns.blunder_categories.map((row) => row.total_win_pct_lost)
    );
  }, [patterns]);

  const trendData: TrendDatum[] = useMemo(() => {
    if (!patterns) return [];
    const points: AccuracyTrendPoint[] = patterns.accuracy_trend.filter(
      (pt) => pt.accuracy_me !== null
    );
    return points.map((pt, i) => ({
      index: i + 1,
      gameId: pt.game_id,
      label: pt.played_at ? formatDateShort(pt.played_at) : `#${pt.game_id}`,
      opening: pt.opening_name,
      accuracy: pt.accuracy_me ?? 0,
      errors: pt.errors,
      result: pt.result ?? "—",
    }));
  }, [patterns]);

  const coverage = patterns?.coverage;
  const smallSample =
    coverage !== undefined &&
    coverage.analyzed_games > 0 &&
    coverage.analyzed_games < coverage.min_games_recommended;
  const noAnalyzedGames = coverage !== undefined && coverage.analyzed_games === 0;
  const clockStats = patterns?.clock_summary;

  return (
    <article className={styles.page}>
      <div className={styles.printBanner}>
        <span className="section-label">Blunderproof · Weekly summary</span>
        <span className="mono">
          Generated {new Date().toLocaleDateString()} · Last {lastN} games
        </span>
      </div>

      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Study notebook</span>
          <h1>Patterns</h1>
          {coverage && (
            <p className={`mono ${styles.coverageLine}`}>{coverage.label}</p>
          )}
        </div>

        <div className={styles.controls}>
          <label htmlFor="patterns-window" className="section-label">
            Window
          </label>
          <select
            id="patterns-window"
            className={`select ${styles.windowSelect}`}
            value={lastN}
            onChange={(e) => setLastN(Number(e.target.value))}
          >
            <option value={10}>Last 10 games</option>
            <option value={20}>Last 20 games</option>
            <option value={30}>Last 30 games</option>
          </select>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => window.print()}
          >
            Weekly summary
          </button>
        </div>
      </header>

      {loading ? (
        <SkeletonAnalytics />
      ) : error ? (
        <div className={`${styles.notice} bp-slide-down`} role="alert">
          <p className={styles.errorText}>{error}</p>
        </div>
      ) : !patterns || !focus || !coverage ? null : noAnalyzedGames ? (
        <div className={`${styles.emptyBlock} bp-slide-up`}>
          <h2>No analyzed games in this window</h2>
          <p className={styles.bodyText}>
            {coverage.recent_games_found > 0
              ? `Found ${coverage.recent_games_found} stored games in your last ${coverage.requested_last}, but none are analyzed yet. Run analysis from the Games table first.`
              : "No stored games matched your username yet. Sync from Chess.com or import a PGN in Games."}
          </p>
          <div className={styles.emptyActions}>
            <Link to="/games" className="btn btn-secondary btn-sm">
              Go to Games
            </Link>
          </div>
        </div>
      ) : (
        <div className={styles.flow}>
          {smallSample && (
            <div className={styles.notice}>
              <span className="section-label">Small sample</span>
              <p className={styles.bodyText}>
                Only <span className="mono">{coverage.analyzed_games}</span> of your last{" "}
                <span className="mono">{coverage.recent_games_found}</span> games are
                analyzed. Patterns settle after at least{" "}
                <span className="mono">{coverage.min_games_recommended}</span> analyzed
                games.
              </p>
            </div>
          )}

          {/* Editorial Focus Statement */}
          <section className={`${styles.focusSection} bp-stagger`} style={staggerStyle(0)}>
            <div className={styles.focusHeaderRow}>
              <span className="section-label">Primary focus</span>
              {focus.primary_category && (
                <Link
                  to={`/drills?category=${encodeURIComponent(focus.primary_category)}`}
                  className={styles.trainLink}
                >
                  Train this
                </Link>
              )}
            </div>

            <h2 className={styles.focusHeadline}>{focus.headline}</h2>
            <p className={styles.focusReason}>{focus.reason}</p>

            {focus.coach_paragraph && (
              <p className={styles.coachParagraph}>{focus.coach_paragraph}</p>
            )}

            <div className={styles.summaryStrip}>
              <div className={styles.summaryMetric}>
                <span className={styles.metricValue}>
                  {patterns.average_accuracy !== null ? (
                    <CountUpValue value={patterns.average_accuracy} decimals={1} suffix="%" />
                  ) : (
                    "—"
                  )}
                </span>
                <span className="section-label">Mean accuracy</span>
              </div>
              <div className={styles.summaryMetric}>
                <span className={styles.metricValue}>
                  <CountUpValue value={patterns.errors_per_game} decimals={1} />
                </span>
                <span className="section-label">Mistakes + blunders / game</span>
              </div>
              <div className={styles.summaryMetric}>
                <span className={styles.metricValue}>
                  <CountUpValue value={focus.total_win_pct_lost} decimals={1} />
                </span>
                <span className="section-label">Win % lost to focus</span>
              </div>
            </div>

            {focus.secondary && (
              <div className={styles.secondaryNote}>
                <span className="section-label">Secondary leak</span>
                <div>
                  <strong className={styles.secondaryTitle}>
                    {focus.secondary.title}
                  </strong>
                  <p className={styles.muted}>{focus.secondary.detail}</p>
                </div>
              </div>
            )}

            {focus.evidence.length > 0 && (
              <div className={styles.evidenceBlock}>
                <span className="section-label">Positions from your games</span>
                <ul className={styles.evidenceList}>
                  {focus.evidence.map((ev) => (
                    <li
                      key={`${ev.game_id}-${ev.ply}`}
                      className={styles.evidenceItem}
                    >
                      <Link
                        to={`/games/${ev.game_id}?ply=${ev.ply}`}
                        className={styles.evidenceLink}
                      >
                        <span className={`mono ${styles.evidenceMove}`}>
                          {ev.move_number}
                          {ev.color === "white" ? "." : "..."} {ev.san}
                        </span>
                        <span className={styles.evidenceMeta}>
                          {ev.opening_name ?? "Opening unknown"} ·{" "}
                          <span className="mono">
                            -{ev.win_pct_lost.toFixed(1)} win%
                          </span>
                          {ev.best_san ? ` · Best ${ev.best_san}` : ""}
                        </span>
                        <span className={styles.evidenceAction}>Review</span>
                      </Link>
                      {ev.template_text && (
                        <p className={styles.evidenceTemplate}>{ev.template_text}</p>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {/* Blunder Types (horizontal bars, direct labels) */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(1)}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Taxonomy</span>
                <h3>Blunder types weighted by win% lost</h3>
              </div>
              <span className={`mono ${styles.muted}`}>
                {patterns.total_errors} mistakes & blunders · {patterns.total_inaccuracies}{" "}
                inaccuracies
              </span>
            </div>

            {patterns.blunder_categories.length === 0 ? (
              <p className={styles.muted}>
                No categorized inaccuracies or blunders recorded in this window.
              </p>
            ) : (
              <div className={styles.barsList}>
                {patterns.blunder_categories.map((row) => {
                  const widthPct = Math.max(
                    3,
                    (row.total_win_pct_lost / maxCategoryLoss) * 100
                  );
                  return (
                    <div key={row.category} className={styles.barRow}>
                      <div className={styles.barLabelCol}>
                        <span className={styles.barName}>
                          {formatCategory(row.category)}
                        </span>
                        <span className={`mono ${styles.barSub}`}>
                          {row.count} total ({row.blunders} blunders, {row.mistakes}{" "}
                          mistakes)
                        </span>
                      </div>

                      <div className={styles.barTrack} aria-hidden="true">
                        <div
                          className={`${styles.barFill} bp-bar-grow`}
                          style={{ width: `${widthPct}%` }}
                        />
                      </div>

                      <div className={styles.barRightCol}>
                        <span className={`mono ${styles.barMetric}`}>
                          {row.total_win_pct_lost.toFixed(1)} win%
                        </span>
                        <Link
                          to={`/drills?category=${encodeURIComponent(row.category)}`}
                          className={styles.trainLink}
                        >
                          Train this
                        </Link>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* By Phase & By Color */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(2)}>
            <div className={styles.twoCol}>
              <div>
                <div className={styles.sectionHeader}>
                  <div>
                    <span className="section-label">Stage</span>
                    <h3>By phase</h3>
                  </div>
                </div>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Phase</th>
                      <th className={styles.numCol}>Moves</th>
                      <th className={styles.numCol}>Errors</th>
                      <th className={styles.numCol}>Rate</th>
                      <th className={styles.numCol}>Win% lost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {patterns.by_phase.map((row) => (
                      <tr key={row.phase}>
                        <td className={styles.capCell}>{row.phase}</td>
                        <td className={`mono ${styles.numCol}`}>{row.moves}</td>
                        <td className={`mono ${styles.numCol}`}>{row.errors}</td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.moves > 0 ? `${row.error_rate_pct.toFixed(1)}%` : "—"}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.total_win_pct_lost.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div>
                <div className={styles.sectionHeader}>
                  <div>
                    <span className="section-label">Side</span>
                    <h3>By color</h3>
                  </div>
                </div>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Color</th>
                      <th className={styles.numCol}>Games</th>
                      <th className={styles.numCol}>W-D-L</th>
                      <th className={styles.numCol}>Accuracy</th>
                      <th className={styles.numCol}>Error rate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {patterns.by_color.map((row) => (
                      <tr key={row.color}>
                        <td className={styles.capCell}>{row.color}</td>
                        <td className={`mono ${styles.numCol}`}>{row.games}</td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.wins}-{row.draws}-{row.losses}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.avg_accuracy !== null
                            ? `${row.avg_accuracy.toFixed(1)}%`
                            : "—"}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.moves > 0 ? `${row.error_rate_pct.toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          {/* Accuracy Trend */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(3)}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Trajectory</span>
                <h3>Accuracy trend</h3>
              </div>
              {patterns.average_accuracy !== null && (
                <span className={`mono ${styles.muted}`}>
                  Mean {patterns.average_accuracy.toFixed(1)}% across {trendData.length}{" "}
                  games
                </span>
              )}
            </div>

            {trendData.length < 2 ? (
              <p className={styles.muted}>
                At least two analyzed games with accuracy scores are needed to plot a
                trend.
              </p>
            ) : (
              <div className={styles.chartWrap}>
                <ResponsiveContainer width="100%" height={190}>
                  <AreaChart
                    data={trendData}
                    margin={{ top: 10, right: 16, bottom: 4, left: -12 }}
                  >
                    <XAxis
                      dataKey="label"
                      tick={{
                        fontSize: 10,
                        fill: "var(--ink-faint)",
                        fontFamily: "var(--font-mono)",
                      }}
                      axisLine={{ stroke: "var(--line)" }}
                      tickLine={false}
                      minTickGap={22}
                    />
                    <YAxis
                      domain={[30, 100]}
                      ticks={[40, 60, 80, 100]}
                      tick={{
                        fontSize: 10,
                        fill: "var(--ink-faint)",
                        fontFamily: "var(--font-mono)",
                      }}
                      axisLine={false}
                      tickLine={false}
                    />
                    {patterns.average_accuracy !== null && (
                      <ReferenceLine
                        y={patterns.average_accuracy}
                        stroke="var(--line-strong)"
                        strokeDasharray="3 3"
                      />
                    )}
                    <Tooltip
                      content={<TrendTooltip />}
                      cursor={{ stroke: "var(--line-strong)" }}
                    />
                    <Area
                      type="monotone"
                      dataKey="accuracy"
                      stroke="var(--ink)"
                      strokeWidth={1.5}
                      fill="var(--accent)"
                      fillOpacity={0.08}
                      dot={{ r: 3, fill: "var(--accent)", stroke: "var(--bg)", strokeWidth: 1 }}
                      activeDot={{ r: 4, fill: "var(--ink)", stroke: "var(--bg)" }}
                      isAnimationActive={!reducedMotion}
                      animationDuration={380}
                      animationEasing="ease-out"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>

          {/* Clock section (reusing Phase 5 clock stats) */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(4)}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Time management</span>
                <h3>Clock</h3>
              </div>
              {clockStats && (
                <span className={`mono ${styles.muted}`}>
                  {clockStats.coverage.included_games} timed games ·{" "}
                  {clockStats.error_share_under_10pct.share_pct.toFixed(1)}% of errors
                  under 10% clock
                </span>
              )}
            </div>

            {!clockStats || clockStats.coverage.included_games === 0 ? (
              <p className={styles.muted}>
                No analyzed timed games with clock comments in this window.
              </p>
            ) : (
              <div className={styles.clockBlock}>
                {clockStats.findings.length > 0 && (
                  <ul className={styles.sentenceList}>
                    {clockStats.findings.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                )}

                <div className={styles.twoCol}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Clock bucket</th>
                        <th className={styles.numCol}>Moves</th>
                        <th className={styles.numCol}>Mistakes</th>
                        <th className={styles.numCol}>Blunders</th>
                        <th className={styles.numCol}>Error rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {clockStats.buckets.map((row) => (
                        <tr key={row.bucket}>
                          <td className="mono">{row.bucket}</td>
                          <td className={`mono ${styles.numCol}`}>{row.moves}</td>
                          <td className={`mono ${styles.numCol}`}>{row.mistakes}</td>
                          <td className={`mono ${styles.numCol}`}>{row.blunders}</td>
                          <td className={`mono ${styles.numCol}`}>
                            {row.moves > 0 ? `${row.error_rate_pct.toFixed(1)}%` : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Phase pace</th>
                        <th className={styles.numCol}>My moves</th>
                        <th className={styles.numCol}>My avg</th>
                        <th className={styles.numCol}>Opponent avg</th>
                      </tr>
                    </thead>
                    <tbody>
                      {clockStats.by_phase.map((row) => (
                        <tr key={row.phase}>
                          <td className={styles.capCell}>{row.phase}</td>
                          <td className={`mono ${styles.numCol}`}>{row.my_moves}</td>
                          <td className={`mono ${styles.numCol}`}>
                            {formatAvgSeconds(row.my_avg_time_ms)}
                          </td>
                          <td className={`mono ${styles.numCol}`}>
                            {formatAvgSeconds(row.opp_avg_time_ms)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>

          {/* Openings Table */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(5)}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Repertoire</span>
                <h3>Openings</h3>
              </div>
              <span className={`mono ${styles.muted}`}>
                {patterns.by_opening.length} opening families
              </span>
            </div>

            {patterns.by_opening.length === 0 ? (
              <p className={styles.muted}>No opening lines tagged in this window.</p>
            ) : (
              <div className={styles.tableScroll}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Opening family</th>
                      <th className={styles.numCol}>Games</th>
                      <th className={styles.numCol}>Score</th>
                      <th className={styles.numCol}>Errors</th>
                      <th className={styles.numCol}>Error rate</th>
                      <th className={styles.numCol}>Win% lost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {patterns.by_opening.map((row) => (
                      <tr key={row.family}>
                        <td>
                          {row.eco && (
                            <span className={`mono ${styles.ecoTag}`}>{row.eco}</span>
                          )}
                          <span>{row.family}</span>
                        </td>
                        <td className={`mono ${styles.numCol}`}>{row.games}</td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.score_pct.toFixed(0)}% ({row.wins}-{row.draws}-{row.losses})
                        </td>
                        <td className={`mono ${styles.numCol}`}>{row.errors}</td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.moves > 0 ? `${row.error_rate_pct.toFixed(1)}%` : "—"}
                        </td>
                        <td className={`mono ${styles.numCol}`}>
                          {row.total_win_pct_lost.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Recurring Motifs */}
          <section className={`${styles.section} bp-stagger`} style={staggerStyle(6)}>
            <div className={styles.sectionHeader}>
              <div>
                <span className="section-label">Cross-game motifs</span>
                <h3>Recurring patterns</h3>
              </div>
            </div>

            {patterns.recurring_motifs.length === 0 ? (
              <p className={styles.muted}>
                No single piece, square, or tactical motif repeated twice yet in this
                window.
              </p>
            ) : (
              <ul className={styles.motifList}>
                {patterns.recurring_motifs.map((motif) => (
                  <li
                    key={`${motif.kind}-${motif.key}`}
                    className={styles.motifItem}
                  >
                    <p className={styles.motifSentence}>{motif.sentence}</p>
                    {motif.category && (
                      <Link
                        to={`/drills?category=${encodeURIComponent(motif.category)}`}
                        className={styles.trainLink}
                      >
                        Train this
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </article>
  );
}
