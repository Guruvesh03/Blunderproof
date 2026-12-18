import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
} from "react";
import { useNavigate } from "react-router-dom";
import { analyzeGameInBrowser, ENGINE_MODE } from "../engine";
import {
  api,
  ApiError,
  type AnalysisJob,
  type GameSummary,
  type IngestResponse,
} from "../lib/api";
import styles from "./GamesPage.module.css";

const PAGE_SIZE = 25;

function formatShortDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toISOString().slice(0, 10);
}

function statusDotClass(status: GameSummary["analysis_status"]): string {
  switch (status) {
    case "done":
      return styles.dotDone;
    case "running":
      return styles.dotRunning;
    case "queued":
      return styles.dotQueued;
    case "failed":
      return styles.dotFailed;
    default:
      return styles.dotIdle;
  }
}

function statusLabel(status: GameSummary["analysis_status"]): string {
  return status === "not_analyzed" ? "not analyzed" : status;
}

export function GamesPage() {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [games, setGames] = useState<GameSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [timeClass, setTimeClass] = useState("");
  const [color, setColor] = useState("");
  const [result, setResult] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Sync & Import state
  const [syncing, setSyncing] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [pgnText, setPgnText] = useState("");
  const [pgnUsername, setPgnUsername] = useState("");
  const [importing, setImporting] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [summaryMessage, setSummaryMessage] = useState<string | null>(null);

  // Analysis jobs polling
  const [recentCount, setRecentCount] = useState(10);
  const [queuingRecent, setQueuingRecent] = useState(false);
  const [jobs, setJobs] = useState<AnalysisJob[]>([]);
  const [browserProgress, setBrowserProgress] = useState<{
    gameId: number;
    completed: number;
    total: number;
  } | null>(null);

  const loadGames = useCallback(async () => {
    try {
      const data = await api.listGames({
        time_class: timeClass || undefined,
        color: color || undefined,
        result: result || undefined,
        status: statusFilter || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      setGames(data.items);
      setTotal(data.total);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load games.");
    } finally {
      setLoading(false);
    }
  }, [timeClass, color, result, statusFilter, offset]);

  const loadJobs = useCallback(async () => {
    try {
      const list = await api.getJobs();
      setJobs(list);
    } catch {
      // Ignore transient polling failures.
    }
  }, []);

  useEffect(() => {
    void loadGames();
  }, [loadGames]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const activeJobs = useMemo(
    () => jobs.filter((j) => j.status === "queued" || j.status === "running"),
    [jobs]
  );

  const activeJobByGame = useMemo(() => {
    const map = new Map<number, AnalysisJob>();
    for (const j of activeJobs) {
      if (!map.has(j.game_id)) {
        map.set(j.game_id, j);
      }
    }
    return map;
  }, [activeJobs]);

  const hadActiveRef = useRef(false);
  useEffect(() => {
    if (activeJobs.length > 0) {
      hadActiveRef.current = true;
      const timer = window.setInterval(() => {
        void loadJobs();
        void loadGames();
      }, 1500);
      return () => window.clearInterval(timer);
    }
    if (hadActiveRef.current) {
      hadActiveRef.current = false;
      void loadGames();
    }
    return undefined;
  }, [activeJobs.length, loadGames, loadJobs]);

  function formatIngestSummary(prefix: string, res: IngestResponse): string {
    const reasons = Object.entries(res.skipped_reasons)
      .filter(([, count]) => count > 0)
      .map(([reason, count]) => `${reason}: ${count}`)
      .join(", ");
    const base = `${prefix}: ${res.imported} imported, ${res.duplicates} duplicates, ${res.skipped} skipped`;
    return reasons ? `${base} (${reasons}).` : `${base}.`;
  }

  async function handleSync() {
    setSyncing(true);
    setError(null);
    setSummaryMessage(null);
    try {
      const res = await api.syncGames();
      setSummaryMessage(formatIngestSummary("Chess.com sync", res));
      setOffset(0);
      await loadGames();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chess.com sync failed.");
    } finally {
      setSyncing(false);
    }
  }

  async function handleImportSubmit(event: FormEvent) {
    event.preventDefault();
    if (!pgnText.trim()) return;
    setImporting(true);
    setError(null);
    setSummaryMessage(null);
    try {
      const res = await api.importPgn({
        pgn: pgnText,
        my_username: pgnUsername.trim() ? pgnUsername.trim() : undefined,
      });
      setSummaryMessage(formatIngestSummary("PGN import", res));
      setPgnText("");
      setOffset(0);
      await loadGames();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "PGN import failed.");
    } finally {
      setImporting(false);
    }
  }

  async function handleFileRead(file: File | undefined) {
    if (!file) return;
    const text = await file.text();
    setPgnText(text);
    setShowImport(true);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragOver(false);
    const file = event.dataTransfer.files?.[0];
    void handleFileRead(file);
  }

  async function handleAnalyzeOne(gameId: number) {
    setError(null);
    if (ENGINE_MODE === "browser") {
      try {
        setBrowserProgress({ gameId, completed: 0, total: 1 });
        await analyzeGameInBrowser(gameId, (completed, total) => {
          setBrowserProgress({ gameId, completed, total });
        });
        setBrowserProgress(null);
        await loadGames();
      } catch (err) {
        setBrowserProgress(null);
        setError(err instanceof Error ? err.message : "Browser Stockfish analysis failed.");
      }
      return;
    }
    try {
      await api.analyzeGame(gameId);
      await Promise.all([loadJobs(), loadGames()]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to queue analysis.");
    }
  }

  async function handleAnalyzeRecent() {
    setQueuingRecent(true);
    setError(null);
    if (ENGINE_MODE === "browser") {
      try {
        const wantTotal = Math.max(1, recentCount);
        const collected: GameSummary[] = [];
        for (let pageOffset = 0; collected.length < wantTotal; pageOffset += 100) {
          const batchLimit = Math.min(100, wantTotal - collected.length);
          const list = await api.listGames({ limit: batchLimit, offset: pageOffset });
          collected.push(...list.items);
          if (list.items.length < batchLimit) break;
        }
        const targets = collected.filter((g) => g.analysis_status !== "done");
        let completedGames = 0;
        for (const g of targets) {
          setBrowserProgress({ gameId: g.id, completed: 0, total: 1 });
          await analyzeGameInBrowser(g.id, (completed, total) => {
            setBrowserProgress({ gameId: g.id, completed, total });
          });
          completedGames += 1;
          await loadGames();
        }
        setBrowserProgress(null);
        setSummaryMessage(`Analyzed ${completedGames} recent games in browser Stockfish.`);
      } catch (err) {
        setBrowserProgress(null);
        setError(err instanceof Error ? err.message : "Browser Stockfish analysis failed.");
      } finally {
        setQueuingRecent(false);
      }
      return;
    }
    try {
      const res = await api.analyzeRecent(Math.max(1, recentCount));
      setSummaryMessage(`Queued ${res.queued_count} recent games for analysis.`);
      await Promise.all([loadJobs(), loadGames()]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to queue recent games.");
    } finally {
      setQueuingRecent(false);
    }
  }

  function resetFilters() {
    setTimeClass("");
    setColor("");
    setResult("");
    setStatusFilter("");
    setOffset(0);
  }

  const hasFilters = Boolean(timeClass || color || result || statusFilter);

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div className={styles.titleBlock}>
          <span className="section-label">Archive</span>
          <div className={styles.titleRow}>
            <h1>Games</h1>
            <span className={`mono ${styles.count}`}>{total} stored</span>
          </div>
        </div>

        <div className={styles.toolbar}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleSync}
            disabled={syncing}
          >
            {syncing ? "Syncing..." : "Sync from chess.com"}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setShowImport((prev) => !prev)}
            aria-expanded={showImport}
          >
            {showImport ? "Hide PGN import" : "Import PGN"}
          </button>

          <div className={styles.recentGroup}>
            <label htmlFor="recent-n" className="section-label">
              Analyze recent
            </label>
            <input
              id="recent-n"
              type="number"
              min={1}
              max={200}
              className={`input mono ${styles.recentInput}`}
              value={recentCount}
              onChange={(e) => setRecentCount(Number(e.target.value) || 10)}
            />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleAnalyzeRecent}
              disabled={queuingRecent}
            >
              {queuingRecent ? "Queuing..." : "Run"}
            </button>
          </div>
        </div>
      </header>

      {summaryMessage && (
        <div className={`panel ${styles.banner}`} role="status">
          <span>{summaryMessage}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setSummaryMessage(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div className={`panel ${styles.errorBanner}`} role="alert">
          <span>{error}</span>
        </div>
      )}

      {(activeJobs.length > 0 || browserProgress !== null) && (
        <div className={`panel ${styles.jobsBar}`} aria-live="polite">
          <span className="section-label">
            {browserProgress ? "Browser Stockfish" : "Analysis queue"}
          </span>
          <div className={styles.jobsList}>
            {browserProgress && (
              <span className={`mono ${styles.jobItem}`}>
                Game #{browserProgress.gameId} ·{" "}
                {Math.round((browserProgress.completed / Math.max(1, browserProgress.total)) * 100)}% (
                {browserProgress.completed}/{browserProgress.total} positions)
              </span>
            )}
            {activeJobs.slice(0, 4).map((job) => (
              <span key={job.id} className={`mono ${styles.jobItem}`}>
                Game #{job.game_id} · {job.status} · {Math.round(job.progress * 100)}%
              </span>
            ))}
          </div>
        </div>
      )}

      {showImport && (
        <form className={`panel ${styles.importPanel}`} onSubmit={handleImportSubmit}>
          <div className={styles.importHeader}>
            <div>
              <h2>Import PGN</h2>
              <p className={styles.muted}>
                Paste single or multi-game PGN text, or drop a .pgn file below.
              </p>
            </div>
            <div className={styles.importUserField}>
              <label htmlFor="pgn-username" className="section-label">
                My username (optional)
              </label>
              <input
                id="pgn-username"
                type="text"
                className="input"
                value={pgnUsername}
                onChange={(e) => setPgnUsername(e.target.value)}
                placeholder="Matches White/Black header"
              />
            </div>
          </div>

          <div
            className={dragOver ? `${styles.dropZone} ${styles.dropZoneActive}` : styles.dropZone}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
          >
            <textarea
              className="textarea"
              rows={7}
              value={pgnText}
              onChange={(e) => setPgnText(e.target.value)}
              placeholder='[Event "Paris Opera"] ... 1. e4 e5 ...'
              aria-label="PGN text"
            />
            <div className={styles.dropFooter}>
              <span className={styles.muted}>Drop a .pgn file onto the text area or choose a file.</span>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pgn,.txt"
                className={styles.hiddenFile}
                onChange={(e) => void handleFileRead(e.target.files?.[0])}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => fileInputRef.current?.click()}
              >
                Choose .pgn file
              </button>
            </div>
          </div>

          <div className={styles.importActions}>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={importing || !pgnText.trim()}
            >
              {importing ? "Importing..." : "Import games"}
            </button>
          </div>
        </form>
      )}

      <div className={styles.filters}>
        <select
          className={`select ${styles.filterSelect}`}
          aria-label="Filter by time class"
          value={timeClass}
          onChange={(e) => {
            setTimeClass(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All time classes</option>
          <option value="blitz">blitz</option>
          <option value="rapid">rapid</option>
          <option value="bullet">bullet</option>
          <option value="daily">daily</option>
        </select>

        <select
          className={`select ${styles.filterSelect}`}
          aria-label="Filter by my color"
          value={color}
          onChange={(e) => {
            setColor(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">Both colors</option>
          <option value="white">white</option>
          <option value="black">black</option>
        </select>

        <select
          className={`select ${styles.filterSelect}`}
          aria-label="Filter by result"
          value={result}
          onChange={(e) => {
            setResult(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All results</option>
          <option value="win">win</option>
          <option value="loss">loss</option>
          <option value="draw">draw</option>
        </select>

        <select
          className={`select ${styles.filterSelect}`}
          aria-label="Filter by analysis status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All statuses</option>
          <option value="not_analyzed">not analyzed</option>
          <option value="queued">queued</option>
          <option value="running">running</option>
          <option value="done">done</option>
          <option value="failed">failed</option>
        </select>

        {hasFilters && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={resetFilters}>
            Reset
          </button>
        )}
      </div>

      {loading ? (
        <p className={styles.muted}>Loading games.</p>
      ) : games.length === 0 ? (
        <div className={`panel ${styles.emptyState}`}>
          <h2>No games found</h2>
          <p className={styles.muted}>
            {hasFilters
              ? "No stored games match these filters. Clear the filters to view all games."
              : "No games have been imported yet. Sync your recent games from Chess.com or import a PGN."}
          </p>
        </div>
      ) : (
        <div className={`panel ${styles.tableWrap}`}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th className={styles.colDate}>Date</th>
                <th>Opponent</th>
                <th className={styles.colSide}>Side</th>
                <th>Result</th>
                <th className={styles.colOpening}>Opening</th>
                <th className={styles.colAcc}>Acc</th>
                <th>Status</th>
                <th className={styles.colAction} aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {games.map((game) => {
                const activeJob = activeJobByGame.get(game.id);
                const browserBusy = browserProgress?.gameId === game.id;
                const isBusy =
                  browserBusy ||
                  game.analysis_status === "queued" ||
                  game.analysis_status === "running";
                const opponentLabel = game.opponent_username || "Unknown";

                return (
                  <tr
                    key={game.id}
                    className={styles.row}
                    onClick={() => navigate(`/games/${game.id}`)}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        navigate(`/games/${game.id}`);
                      }
                    }}
                  >
                    <td className={`mono ${styles.colDate} ${styles.muted}`}>
                      {formatShortDate(game.played_at)}
                    </td>
                    <td>
                      <div className={styles.opponentCell}>
                        <span className={styles.opponentName}>{opponentLabel}</span>
                        {game.opponent_rating !== null && (
                          <span className={`mono ${styles.rating}`}>{game.opponent_rating}</span>
                        )}
                      </div>
                    </td>
                    <td className={styles.colSide}>
                      {game.my_color ? (
                        <span
                          className={
                            game.my_color === "white" ? styles.squareWhite : styles.squareBlack
                          }
                          title={`Played as ${game.my_color}`}
                          aria-label={game.my_color}
                        />
                      ) : (
                        <span className={styles.muted}>—</span>
                      )}
                    </td>
                    <td className={styles.resultCell}>
                      <span className={styles.resultText}>{game.result ?? "—"}</span>
                    </td>
                    <td className={styles.colOpening}>
                      <div className={styles.openingCell}>
                        {game.eco && <span className={`mono ${styles.ecoCode}`}>{game.eco}</span>}
                        <span className={styles.openingName}>
                          {game.opening_name || "Unclassified"}
                        </span>
                      </div>
                    </td>
                    <td className={`mono ${styles.colAcc}`}>
                      {game.accuracy_me !== null ? `${game.accuracy_me.toFixed(1)}%` : "—"}
                    </td>
                    <td>
                      <span className={styles.statusTag}>
                        <span className={`${styles.statusDot} ${statusDotClass(game.analysis_status)}`} />
                        <span>
                          {statusLabel(game.analysis_status)}
                          {activeJob && activeJob.status === "running"
                            ? ` ${Math.round(activeJob.progress * 100)}%`
                            : ""}
                        </span>
                      </span>
                    </td>
                    <td className={styles.colAction}>
                      {game.analysis_status !== "done" && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={isBusy}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleAnalyzeOne(game.id);
                          }}
                        >
                          {isBusy ? "Queued" : "Analyze"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE && (
        <div className={styles.pagination}>
          <span className={`mono ${styles.muted}`}>
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <div className={styles.pageButtons}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
