import { Suspense, useEffect, useState, type FormEvent } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  getStoredAppToken,
  setStoredAppToken,
  subscribeAuthRequired,
} from "../lib/api";
import type { ThemeMode } from "../lib/theme";
import { SkeletonRouteView } from "./MotionPrimitives";
import styles from "./AppShell.module.css";

interface AppShellProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
}

const NAV_ITEMS = [
  { to: "/games", label: "Games" },
  { to: "/patterns", label: "Patterns" },
  { to: "/drills", label: "Drills" },
  { to: "/openings", label: "Openings" },
  { to: "/practice", label: "Practice" },
  { to: "/settings", label: "Settings" },
];

function routeTransitionKey(pathname: string): string {
  if (/^\/games\/\d+/.test(pathname)) return "review";
  const seg = pathname.split("/")[1];
  return seg || "games";
}

export function AppShell({ theme, onToggleTheme }: AppShellProps) {
  const location = useLocation();
  const [authPromptOpen, setAuthPromptOpen] = useState(false);
  const [tokenInput, setTokenInput] = useState(getStoredAppToken);

  useEffect(() => {
    return subscribeAuthRequired(() => {
      setTokenInput(getStoredAppToken());
      setAuthPromptOpen(true);
    });
  }, []);

  useEffect(() => {
    if (!authPromptOpen) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setAuthPromptOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [authPromptOpen]);

  function handleSaveToken(event: FormEvent) {
    event.preventDefault();
    setStoredAppToken(tokenInput);
    setAuthPromptOpen(false);
    window.location.reload();
  }

  const pageKey = routeTransitionKey(location.pathname);

  return (
    <div className={`${styles.layout} bp-fade-in`}>
      <aside className={styles.rail} aria-label="Primary navigation">
        <div className={styles.brand}>
          <NavLink to="/games" className={styles.wordmark}>
            <svg
              className={styles.brandMark}
              viewBox="0 0 24 24"
              width="17"
              height="17"
              fill="none"
              aria-hidden="true"
            >
              <rect x="2" y="2" width="12" height="12" rx="1" fill="var(--line-strong)" />
              <rect x="10" y="10" width="12" height="12" rx="1" fill="var(--accent)" />
            </svg>
            <span className={styles.wordmarkText}>Blunderproof</span>
          </NavLink>
        </div>

        <nav className={styles.nav}>
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                isActive ? `${styles.navLink} ${styles.navLinkActive}` : styles.navLink
              }
            >
              <span className={styles.navLabel}>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className={styles.railFooter}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onToggleTheme}
            aria-label={`Switch theme (current: ${theme})`}
          >
            Theme: {theme === "midnight" ? "Midnight steel" : "Frost"}
          </button>
        </div>
      </aside>

      <main className={styles.main}>
        <div key={pageKey} className={`${styles.content} bp-page-enter`}>
          <Suspense fallback={<SkeletonRouteView />}>
            <Outlet />
          </Suspense>
        </div>
      </main>

      {authPromptOpen && (
        <div
          className={`${styles.authBackdrop} bp-fade-in`}
          role="dialog"
          aria-modal="true"
          aria-label="Access token"
        >
          <form className={`panel ${styles.authModal} bp-scale-in`} onSubmit={handleSaveToken}>
            <span className="section-label">Authentication</span>
            <h2>Enter access token</h2>
            <p className={styles.authText}>
              This server requires an APP_TOKEN bearer credential. Your token is stored locally in this browser.
            </p>
            <input
              type="password"
              className="input mono"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Paste APP_TOKEN"
              autoFocus
            />
            <div className={styles.authActions}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setAuthPromptOpen(false)}
              >
                Dismiss
              </button>
              <button type="submit" className="btn btn-primary btn-sm">
                Save token
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
