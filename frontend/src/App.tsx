import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { applyTheme, getInitialTheme, type ThemeMode } from "./lib/theme";
import { DrillsPage } from "./pages/DrillsPage";
import { GamesPage } from "./pages/GamesPage";
import { OpeningsPage } from "./pages/OpeningsPage";
import { PatternsPage } from "./pages/PatternsPage";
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
          <Route path="/patterns" element={<PatternsPage />} />
          <Route path="/drills" element={<DrillsPage theme={theme} />} />
          <Route path="/openings" element={<OpeningsPage theme={theme} />} />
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
