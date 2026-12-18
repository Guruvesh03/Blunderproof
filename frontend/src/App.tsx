import { lazy, Suspense, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { SkeletonRouteView } from "./components/MotionPrimitives";
import { applyTheme, getInitialTheme, type ThemeMode } from "./lib/theme";

const GamesPage = lazy(() =>
  import("./pages/GamesPage").then((m) => ({ default: m.GamesPage }))
);
const ReviewPage = lazy(() =>
  import("./pages/ReviewPage").then((m) => ({ default: m.ReviewPage }))
);
const PatternsPage = lazy(() =>
  import("./pages/PatternsPage").then((m) => ({ default: m.PatternsPage }))
);
const DrillsPage = lazy(() =>
  import("./pages/DrillsPage").then((m) => ({ default: m.DrillsPage }))
);
const OpeningsPage = lazy(() =>
  import("./pages/OpeningsPage").then((m) => ({ default: m.OpeningsPage }))
);
const PracticePage = lazy(() =>
  import("./pages/PracticePage").then((m) => ({ default: m.PracticePage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

function RouteLoadingFallback() {
  return (
    <div style={{ padding: "24px" }}>
      <SkeletonRouteView />
    </div>
  );
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  function handleToggleTheme() {
    setTheme((prev) => (prev === "midnight" ? "frost" : "midnight"));
  }

  return (
    <BrowserRouter>
      <Suspense fallback={<RouteLoadingFallback />}>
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
            <Route path="/practice" element={<PracticePage theme={theme} />} />
            <Route
              path="/settings"
              element={<SettingsPage theme={theme} onChangeTheme={setTheme} />}
            />
            <Route path="*" element={<Navigate to="/games" replace />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default App;
