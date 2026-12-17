import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, type ClockStatsResponse } from "../lib/api";
import styles from "./PatternsPage.module.css";

type PatternsTab = "clock" | "blunders";

function formatAvgSeconds(ms: number | null): string {
  if (ms === null || ms === undefined) return "—";
  return `${(ms / 1000).toFixed(1)}s`;
}

export function PatternsPage() {
  const [tab, setTab] = useState<PatternsTab>("clock");
  const [lastN, setLastN] = useState(25);
  const [stats, setStats] = useState<ClockStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getClockStats(lastN)
      .then((data) => {
        if (!active) return;
        setStats(data);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof ApiError ? err.message : "Failed to load clock analytics.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [lastN]);

  const coverage = stats?.coverage;
  const enoughGames =
    coverage !== undefined &&
    coverage.included_games >= coverage.min_games_recommended;

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Diagnostics</span>
          <h1>Patterns</h1>
        </div>

        <div className={styles.controls}>
          <label htmlFor="clock-last-n" className="section-label">
            Window
          </label>
          <select
            id="clock-last-n"
            className={`select ${styles.windowSelect}`}
            value={lastN}
            onChange={(e) => setLastN(Number(e.target.value))}
          >
            <option value={10}>Last 10 games</option>
            <option value={25}>Last 25 games</option>
            <option value={50}>Last 50 games</option>
            <option value={100}>Last 100 games</option>
          </select>
        </div>
      </header>

      <div className={styles.tabs} role="tablist" aria-label="Pattern views">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "clock"}
          className={tab === "clock" ? `${styles.tab} ${styles.tabActive}` : styles.tab}
          onClick={() => setTab("clock")}
        >
          Clock
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "blunders"}
          className={tab === "blunders" ? `${styles.tab} ${styles.tabActive}` : styles.tab}
          onClick={() => setTab("blunders")}
        >
          Blunder taxonomy
        </button>
      </div>

      {tab === "blunders" ? (
        <div className={`panel ${styles.emptyCard}`}>
          <h2>Blunder taxonomy breakdown</h2>
          <p className={styles.muted}>
            Cross-game blunder category aggregation and focus recommendations will be
            added in Phase 7. Use the Clock tab to inspect time-trouble rates now.
          </p>
        </div>
      ) : loading ? (
        <p className={styles.muted}>Loading clock analytics.</p>
      ) : error ? (
        <div className={`panel ${styles.emptyCard}`}>
          <p className={styles.errorText}>{error}</p>
        </div>
      ) : !stats || !coverage ? null : !enoughGames ? (
        <div className={`panel ${styles.emptyCard}`}>
          <h2>More analyzed timed games needed</h2>
          <p className={styles.bodyText}>
            Clock analytics require at least {coverage.min_games_recommended} analyzed
            games with clock timestamps and your username matched. Currently{" "}
            <span className="mono">{coverage.included_games}</span> of{" "}
            <span className="mono">{coverage.recent_games_found}</span> recent games qualify (
            <span className="mono">{coverage.analyzed_games}</span> analyzed).
          </p>
          <div>
            <Link to="/games" className="btn btn-secondary btn-sm">
              Go to Games
            </Link>
          </div>
        </div>
      ) : (
        <div className={styles.content}>
          <div className={styles.coverageRow}>
            <span className="mono">
              Coverage: {coverage.included_games} timed analyzed games out of{" "}
              {coverage.recent_games_found} recent (requested {coverage.requested_last})
            </span>
          </div>

          <div className={styles.statGrid}>
            <div className={`panel ${styles.statCard}`}>
              <span className="section-label">Errors under 10% clock</span>
              <span className={styles.statValue}>
                {stats.error_share_under_10pct.share_pct.toFixed(1)}%
              </span>
              <span className={`mono ${styles.statMeta}`}>
                {stats.error_share_under_10pct.errors_under_10pct} of{" "}
                {stats.error_share_under_10pct.errors_total} mistakes + blunders
              </span>
            </div>

            <div className={`panel ${styles.statCard}`}>
              <span className="section-label">Time trouble & flag losses</span>
              <span className={styles.statValue}>
                {stats.time_trouble_and_lost_on_time_games}
              </span>
              <span className={`mono ${styles.statMeta}`}>
                {stats.time_trouble_games} games under 10% clock · {stats.lost_on_time_games} lost on time
              </span>
            </div>

            <div className={`panel ${styles.statCard}`}>
              <span className="section-label">Pace vs opponent</span>
              <span className={styles.statValue}>
                {formatAvgSeconds(stats.time_usage_vs_opponent.my_avg_time_ms)}
              </span>
              <span className={`mono ${styles.statMeta}`}>
                Opponent avg {formatAvgSeconds(stats.time_usage_vs_opponent.opp_avg_time_ms)}
                {stats.time_usage_vs_opponent.ratio !== null
                  ? ` (${stats.time_usage_vs_opponent.ratio.toFixed(2)}x)`
                  : ""}
              </span>
            </div>
          </div>

          {stats.findings.length > 0 && (
            <div className={`panel ${styles.findingsCard}`}>
              <span className="section-label">Findings</span>
              <ul className={styles.findingsList}>
                {stats.findings.map((line, i) => (
                  <li key={i} className={styles.findingItem}>
                    {line}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className={styles.tableGrid}>
            <div className={`panel ${styles.tableCard}`}>
              <div className={styles.tableHeader}>
                <span className="section-label">Error rate by remaining clock bucket</span>
              </div>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Bucket</th>
                    <th className={styles.numCol}>Moves</th>
                    <th className={styles.numCol}>Mistakes</th>
                    <th className={styles.numCol}>Blunders</th>
                    <th className={styles.numCol}>Error rate</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.buckets.map((row) => (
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
            </div>

            <div className={`panel ${styles.tableCard}`}>
              <div className={styles.tableHeader}>
                <span className="section-label">Average time per move by phase</span>
              </div>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Phase</th>
                    <th className={styles.numCol}>My moves</th>
                    <th className={styles.numCol}>My avg</th>
                    <th className={styles.numCol}>Opponent avg</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.by_phase.map((row) => (
                    <tr key={row.phase}>
                      <td className={styles.phaseCell}>{row.phase}</td>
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
        </div>
      )}
    </section>
  );
}
