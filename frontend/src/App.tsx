import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { applyTheme, getInitialTheme, type ThemeMode } from "./lib/theme";
import { GamesPage } from "./pages/GamesPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { ReviewPage } from "./pages/ReviewPage";
import { SettingsPage } from "./pages/SettingsPage";

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  function handleToggleTheme() {
    setTheme((prev) => (prev === "walnut" ? "paper" : "walnut"));
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route
          element={<AppShell theme={theme} onToggleTheme={handleToggleTheme} />}
        >
          <Route index element={<Navigate to="/games" replace />} />
          <Route path="/games" element={<GamesPage />} />
          <Route path="/games/:id" element={<ReviewPage theme={theme} />} />
          <Route
            path="/patterns"
            element={
              <PlaceholderPage
                title="Patterns"
                phaseNote="Scheduled for Phase 7"
                description="Cross-game blunder taxonomy and recurring mistake breakdowns will be assembled here in Phase 7. Sync and analyze games first so the underlying move classifications are ready."
              />
            }
          />
          <Route
            path="/drills"
            element={
              <PlaceholderPage
                title="Drills"
                phaseNote="Scheduled for Phase 8"
                description="Timed tactical drills built from your own mistakes and blunders will be added in Phase 8. Review analyzed games in the meantime."
              />
            }
          />
          <Route
            path="/openings"
            element={
              <PlaceholderPage
                title="Openings"
                phaseNote="Scheduled for Phase 9"
                description="Your repertoire report and opening academy courses will be implemented in Phase 9. Sync games from Chess.com or import PGNs to build your history."
              />
            }
          />
          <Route
            path="/settings"
            element={<SettingsPage theme={theme} onChangeTheme={setTheme} />}
          />
          <Route path="*" element={<Navigate to="/games" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
