import { useEffect, useState, type FormEvent } from "react";
import {
  SkeletonTable,
  SpinnerIcon,
  StatusBanner,
} from "../components/MotionPrimitives";
import { OpponentStrengthSelector } from "../components/OpponentStrengthSelector";
import { api, ApiError, type LlmUsageResponse, type PracticeDifficulty } from "../lib/api";
import { staggerStyle } from "../lib/motion";
import type { ThemeMode } from "../lib/theme";
import styles from "./SettingsPage.module.css";

interface SettingsPageProps {
  theme: ThemeMode;
  onChangeTheme: (theme: ThemeMode) => void;
}

export function SettingsPage({ theme, onChangeTheme }: SettingsPageProps) {
  const [username, setUsername] = useState("");
  const [recentLimit, setRecentLimit] = useState(25);
  const [timeClass, setTimeClass] = useState("blitz");
  const [ratingLabel, setRatingLabel] = useState("");
  const [drillTimeSeconds, setDrillTimeSeconds] = useState(10);
  const [preferredStyle, setPreferredStyle] = useState<"none" | "solid" | "balanced" | "sharp">("none");
  const [theoryTolerance, setTheoryTolerance] = useState<"low" | "medium" | "high">("medium");
  const [ratingBand, setRatingBand] = useState<"beginner" | "intermediate" | "advanced">("intermediate");
  const [defaultPracticeDifficulty, setDefaultPracticeDifficulty] = useState("club");
  const [defaultPracticeElo, setDefaultPracticeElo] = useState<number | null>(null);
  const [difficulties, setDifficulties] = useState<PracticeDifficulty[]>([]);
  const [usage, setUsage] = useState<LlmUsageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getSettings(),
      api.getLlmUsage().catch(() => null),
      api.getPracticeDifficulties().catch(() => []),
    ])
      .then(([data, llmData, diffs]) => {
        if (!active) return;
        setUsername(data.username);
        setRecentLimit(data.recent_games_limit);
        setTimeClass(data.time_class);
        setRatingLabel(data.my_rating_label);
        setDrillTimeSeconds(data.drill_time_seconds ?? 10);
        setPreferredStyle(data.preferred_style ?? "none");
        setTheoryTolerance(data.theory_tolerance ?? "medium");
        setRatingBand(data.rating_band ?? "intermediate");
        setDefaultPracticeDifficulty(data.default_practice_difficulty ?? "club");
        setDefaultPracticeElo(data.default_practice_elo ?? null);
        setDifficulties(diffs);
        if (llmData) setUsage(llmData);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load settings.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const updated = await api.updateSettings({
        username: username.trim(),
        recent_games_limit: Number(recentLimit),
        time_class: timeClass,
        my_rating_label: ratingLabel.trim(),
        drill_time_seconds: Math.max(0, Number(drillTimeSeconds) || 0),
        preferred_style: preferredStyle,
        theory_tolerance: theoryTolerance,
        default_practice_difficulty: defaultPracticeDifficulty,
        default_practice_elo: defaultPracticeElo,
      });
      setUsername(updated.username);
      setRecentLimit(updated.recent_games_limit);
      setTimeClass(updated.time_class);
      setRatingLabel(updated.my_rating_label);
      setDrillTimeSeconds(updated.drill_time_seconds);
      setPreferredStyle(updated.preferred_style);
      setTheoryTolerance(updated.theory_tolerance);
      setRatingBand(updated.rating_band);
      setDefaultPracticeDifficulty(updated.default_practice_difficulty);
      setDefaultPracticeElo(updated.default_practice_elo);
      setNotice("Settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to save settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <span className="section-label">Configuration</span>
        <h1>Settings</h1>
        <p className={styles.subtitle}>
          Configure your Chess.com account, sync defaults, and study appearance.
        </p>
      </header>

      {loading ? (
        <SkeletonTable rows={4} />
      ) : (
        <form className={`panel ${styles.form} bp-stagger`} style={staggerStyle(0)} onSubmit={handleSubmit}>
          <div className={styles.field}>
            <label htmlFor="chesscom-username" className={styles.label}>
              Chess.com username
            </label>
            <input
              id="chesscom-username"
              type="text"
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g. hikaru"
              autoComplete="off"
            />
            <span className={styles.hint}>
              Used to fetch recent games and detect your board orientation and result.
            </span>
          </div>

          <div className={styles.row}>
            <div className={styles.field}>
              <label htmlFor="recent-games-limit" className={styles.label}>
                Recent games limit
              </label>
              <input
                id="recent-games-limit"
                type="number"
                min={1}
                max={200}
                className="input mono"
                value={recentLimit}
                onChange={(e) => setRecentLimit(Number(e.target.value) || 25)}
              />
            </div>

            <div className={styles.field}>
              <label htmlFor="time-class" className={styles.label}>
                Default time class
              </label>
              <select
                id="time-class"
                className="select"
                value={timeClass}
                onChange={(e) => setTimeClass(e.target.value)}
              >
                <option value="blitz">blitz</option>
                <option value="rapid">rapid</option>
                <option value="bullet">bullet</option>
                <option value="daily">daily</option>
                <option value="all">all</option>
              </select>
            </div>
          </div>

          <div className={styles.row}>
            <div className={styles.field}>
              <label htmlFor="rating-label" className={styles.label}>
                My rating label
              </label>
              <input
                id="rating-label"
                type="text"
                className="input"
                value={ratingLabel}
                onChange={(e) => setRatingLabel(e.target.value)}
                placeholder="e.g. Blitz 1450"
              />
            </div>

            <div className={styles.field}>
              <label htmlFor="drill-time-seconds" className={styles.label}>
                Drill time limit (seconds)
              </label>
              <input
                id="drill-time-seconds"
                type="number"
                min={0}
                max={300}
                className="input mono"
                value={drillTimeSeconds}
                onChange={(e) => setDrillTimeSeconds(Math.max(0, Number(e.target.value) || 0))}
              />
              <span className={styles.hint}>Default 10s. Set to 0 for untimed drills.</span>
            </div>
          </div>

          <div className={styles.row}>
            <div className={styles.field}>
              <label htmlFor="preferred-style" className={styles.label}>
                Preferred opening style
              </label>
              <select
                id="preferred-style"
                className="select"
                value={preferredStyle}
                onChange={(e) =>
                  setPreferredStyle(
                    e.target.value as "none" | "solid" | "balanced" | "sharp"
                  )
                }
              >
                <option value="none">No preference</option>
                <option value="solid">Solid</option>
                <option value="balanced">Balanced</option>
                <option value="sharp">Sharp</option>
              </select>
              <span className={styles.hint}>
                Used to rank openings in the catalog fit score.
              </span>
            </div>

            <div className={styles.field}>
              <label htmlFor="theory-tolerance" className={styles.label}>
                Theory tolerance
              </label>
              <select
                id="theory-tolerance"
                className="select"
                value={theoryTolerance}
                onChange={(e) =>
                  setTheoryTolerance(e.target.value as "low" | "medium" | "high")
                }
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
              <span className={styles.hint}>
                Derived rating band from label: {ratingBand}.
              </span>
            </div>
          </div>

          <div className={styles.field}>
            <span className={styles.label}>Default computer opponent strength</span>
            <OpponentStrengthSelector
              idPrefix="settings-opponent"
              difficulties={difficulties}
              difficulty={defaultPracticeDifficulty}
              customElo={defaultPracticeElo}
              onChange={(nextDiff, nextElo) => {
                setDefaultPracticeDifficulty(nextDiff);
                setDefaultPracticeElo(nextElo);
              }}
            />
            <span className={styles.hint}>
              Pre-selected when starting new Opening Practice games. Existing active games keep their original strength.
            </span>
          </div>

          <div className={styles.field}>
            <span className={styles.label}>Theme</span>
            <div className={styles.themeGroup} role="radiogroup" aria-label="Color theme">
              <button
                type="button"
                role="radio"
                aria-checked={theme === "midnight"}
                className={theme === "midnight" ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                onClick={() => onChangeTheme("midnight")}
              >
                Midnight steel (Dark)
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={theme === "frost"}
                className={theme === "frost" ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                onClick={() => onChangeTheme("frost")}
              >
                Frost (Light)
              </button>
            </div>
          </div>

          {error && (
            <StatusBanner tone="error" onDismiss={() => setError(null)}>
              {error}
            </StatusBanner>
          )}
          {notice && (
            <StatusBanner tone="success" onDismiss={() => setNotice(null)}>
              {notice}
            </StatusBanner>
          )}

          <div className={styles.actions}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving && <SpinnerIcon />}
              <span>{saving ? "Saving..." : "Save settings"}</span>
            </button>
          </div>
        </form>
      )}

      {usage && (
        <div className={`panel ${styles.usagePanel} bp-stagger`} style={staggerStyle(1)}>
          <div className={styles.usageHeader}>
            <span className="section-label">LLM usage today ({usage.date})</span>
            <span className={`mono ${styles.hint}`}>
              Ask: {usage.ask_requests_today} / {usage.ask_daily_limit}
            </span>
          </div>

          {!usage.configured && (
            <p className={styles.hint}>
              No LLM provider is active. Explanations fall back to deterministic engine
              templates. Configure backend/config/providers.toml and .env to enable coach notes.
            </p>
          )}

          <table className={styles.usageTable}>
            <thead>
              <tr>
                <th>Provider</th>
                <th>Model</th>
                <th>Status</th>
                <th className={styles.numCol}>Requests</th>
              </tr>
            </thead>
            <tbody>
              {usage.providers.map((p) => (
                <tr key={p.name}>
                  <td className="mono">{p.name}</td>
                  <td className={`mono ${styles.hint}`}>{p.model || "—"}</td>
                  <td className={styles.hint}>
                    {p.ready ? "ready" : p.enabled ? "missing key/model" : "disabled"}
                  </td>
                  <td className={`mono ${styles.numCol}`}>
                    {p.requests_today} / {p.daily_request_limit}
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
