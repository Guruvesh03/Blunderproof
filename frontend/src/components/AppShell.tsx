import { NavLink, Outlet } from "react-router-dom";
import type { ThemeMode } from "../lib/theme";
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
  { to: "/settings", label: "Settings" },
];

export function AppShell({ theme, onToggleTheme }: AppShellProps) {
  return (
    <div className={styles.layout}>
      <aside className={styles.rail} aria-label="Primary navigation">
        <div className={styles.brand}>
          <NavLink to="/games" className={styles.wordmark}>
            Blunderproof
          </NavLink>
          <span className={styles.edition}>The Study</span>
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
              {item.label}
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
            Theme: {theme === "walnut" ? "Walnut" : "Paper"}
          </button>
        </div>
      </aside>

      <main className={styles.main}>
        <div className={styles.content}>
          <Outlet />
        </div>
      </main>
    </div>
  );
}
