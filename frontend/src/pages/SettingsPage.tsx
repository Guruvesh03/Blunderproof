import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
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
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getSettings()
      .then((data) => {
        if (!active) return;
        setUsername(data.username);
        setRecentLimit(data.recent_games_limit);
        setTimeClass(data.time_class);
        setRatingLabel(data.my_rating_label);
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
      });
      setUsername(updated.username);
      setRecentLimit(updated.recent_games_limit);
      setTimeClass(updated.time_class);
      setRatingLabel(updated.my_rating_label);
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
        <p className={styles.muted}>Loading settings.</p>
      ) : (
        <form className={`panel ${styles.form}`} onSubmit={handleSubmit}>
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
            <span className={styles.label}>Theme</span>
            <div className={styles.themeGroup} role="radiogroup" aria-label="Color theme">
              <button
                type="button"
                className={theme === "walnut" ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                onClick={() => onChangeTheme("walnut")}
              >
                Walnut (Dark)
              </button>
              <button
                type="button"
                className={theme === "paper" ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
                onClick={() => onChangeTheme("paper")}
              >
                Paper (Light)
              </button>
            </div>
          </div>

          {error && <p className={styles.error}>{error}</p>}
          {notice && <p className={styles.notice}>{notice}</p>}

          <div className={styles.actions}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Save settings"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
