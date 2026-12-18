# Blunderproof — Frontend Documentation

## 1. Routing & Navigation Map

Routes defined in [App.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/App.tsx) (all route pages code-split with `React.lazy` under a `Suspense` boundary inside [AppShell.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/AppShell.tsx)):

```
/                         ──▶ redirect ─▶ /games
├── /games                ──▶ GamesPage (archive, filters, Chess.com sync, PGN import, analysis queue)
├── /games/:id            ──▶ ReviewPage (?ply=N supported; synced eval/clock/board, Explore, Find move, Ask, PGN export)
├── /patterns             ──▶ PatternsPage (focus, evidence -> /games/:id?ply=, clock tables, trend, Weekly summary print)
├── /drills               ──▶ DrillsPage (?category= supported; 15-drill Leitner timed trainer)
├── /openings             ──▶ OpeningsPage (?tab=catalog|report, ?family=, ?course=, ?sec=)
├── /practice             ──▶ PracticePage (?family=&variation= or ?session=N; catalog setup + live game workspace)
├── /settings             ──▶ SettingsPage (Chess.com user, sync/drill/style/theory prefs, theme switch, LLM usage)
└── *                     ──▶ redirect ─▶ /games
```

Primary left-rail links (`AppShell.tsx`): `Games`, `Patterns`, `Drills`, `Openings`, `Practice`, `Settings`, plus persistent Theme toggle button and Bearer `APP_TOKEN` auth modal (triggered on `401`).

---

## 2. Page-by-Page Inventory

| Page | File | APIs Called | Child Components | States Handled |
| :--- | :--- | :--- | :--- | :--- |
| **Games** | [GamesPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/GamesPage.tsx) | `listGames`, `getJobs`, `syncGames`, `importPgn`, `analyzeGame`, `analyzeRecent`, (browser mode: `analyzeGameInBrowser`) | Drag/drop PGN form, live job bar, dense archive table, pagination | Loading text, filter-aware empty states, ingest/error banners, live polling (`1.5s`) |
| **Review** | [ReviewPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/ReviewPage.tsx) | `getGame`, `getJobs`, `getLlmUsage`, `analyzeGame`, `explainMove`, `askPosition`, `evaluatePositionUnified`, `downloadExportPgn` | `ChessBoardView`, `EvalBar`, `EvalGraph`, `ClockGraph` | Loading/not-found guard, unanalyzed CTA + progress, Explore mode with debounced abortable eval, Find-a-better-move spoiler guard |
| **Patterns** | [PatternsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/PatternsPage.tsx) | `getPatternsStats`, `getFocus` | Recharts `AreaChart` (`AccuracyTrend`) | Window selector (`10/20/30`), zero-analyzed empty CTA, small-sample notice (`< 8` analyzed games), print banner |
| **Drills** | [DrillsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/DrillsPage.tsx) | `getSettings`, `getNextDrill`, `generateDrills`, `answerDrill` | `ChessBoardView`, static "Before you move" card, `recharts`-free thin CSS countdown bar | Solving, result replay (playable `best_line`), 15-drill session summary, empty/none-due state + next due timestamp |
| **Openings** | [OpeningsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/OpeningsPage.tsx) | `getOpeningsReport`, `getOpeningProgress`, `getOpeningCourse`, `submitOpeningProgress` | `CatalogBrowseView`, `CatalogFamilyDetail`, `CatalogExplorer`, `ChessBoardView` | Top tabs (`Catalog`, `Your openings`), 8 catalog tabs + 4-slot Suggested Repertoire, Family Overview/Explorer/Games, full-course `Learn`/`Variations`/`Traps`/`Drill` |
| **Practice** | [PracticePage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/PracticePage.tsx) | `getPracticeDifficulties`, `getPracticeRecommendations`, `getPracticeHistory`, `getOpeningsCatalog`, `getPracticeVariations`, `createPracticeSession`, `getPracticeSession` | `PracticeGameView` -> `ChessBoardView` | Hub view (personalized recommendations, catalog search/filter, setup aside, recently practiced, history table linking back to `/openings?family=`), Active session workspace (promotion bar, deviation banner, guided hint/note, move table, post-game report) |
| **Settings** | [SettingsPage.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/pages/SettingsPage.tsx) | `getSettings`, `updateSettings`, `getLlmUsage` | Usage table | Loading, save validation/error feedback, theme switcher (`Midnight steel` / `Frost`), unconfigured-LLM status message |

---

## 3. Reusable Shared Components & Modules

- **[AppShell.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/AppShell.tsx)**: Responsive sticky left rail / mobile top header, brand checker mark SVG, theme switcher, global 401 token modal.
- **[ChessBoardView.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/ChessBoardView.tsx)**: Shared `react-chessboard` wrapper used across Review, Drills, Openings Course Learn/Traps/Drill, Catalog Explorer, and Opening Practice. Standardizes `--board-light`, `--board-dark`, `--board-highlight`, `150ms` animation, `10px` mono notation, optional best-move arrow, and `PieceSet`.
- **[PieceSet.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/PieceSet.tsx)**: Isolates `defaultPieces` (MIT, Ryan Gregory / `react-chessboard`).
- **[EvalBar.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/EvalBar.tsx)**, **[EvalGraph.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/EvalGraph.tsx)**, **[ClockGraph.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/ClockGraph.tsx)**: Token-driven charts/eval indicators using CSS variables (`--ink`, `--accent`, `--cls-mistake`, `--cls-blunder`), 1.5px stroke, mono tooltips, and synced `selectedPly` reference line.
- **[Icons.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/Icons.tsx)**: Minimal inline SVGs (`FlipIcon`, `StepFirstIcon`, `StepPrevIcon`, `StepNextIcon`, `StepLastIcon`).
- **[api.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/api.ts)**, **[chessFormat.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/chessFormat.ts)**, **[theme.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/theme.ts)**: Typed fetch client (`VITE_API_BASE_URL`, `localStorage` Bearer token), chess SAN/clock formatting, and `data-theme` persistence (mapping legacy `walnut`/`paper`/`obsidian`/`ivory` values to `midnight`/`frost`).
- **[engine/index.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/engine/index.ts)** & **[wasmEngine.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/engine/wasmEngine.ts)**: Unified evaluator facade delegating either to `/api/eval` or lazy-loaded Web Worker (`stockfish-19-lite-single.wasm`).

---

## 4. Theme & Design System ("Midnight steel" / "Frost")

All design tokens live in [tokens.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/styles/tokens.css) and base rules in [global.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/styles/global.css).

### Color Tokens
| Token | Midnight steel (default dark) | Frost (light & `@media print`) | Usage |
| :--- | :--- | :--- | :--- |
| `--bg` | `#090C12` | `#F0F2F5` | Canvas & eval bar dark side |
| `--surface` | `#0F141C` | `#F8F9FB` | Left rail, cards, inputs |
| `--surface-2` | `#151B26` | `#E8EBF0` | Active rows, tooltips, banners |
| `--line` | `#1D2531` | `#D5DAE2` | 1px hairlines, table separators |
| `--line-strong` | `#2A3545` | `#BCC4D0` | Secondary outlines, board border, scrollbars |
| `--ink` | `#E9ECF2` | `#11151B` | Primary text, chart line, eval white side |
| `--ink-muted` | `#98A3B3` | `#4E5868` | Section labels, secondary metadata |
| `--ink-faint` | `#788498` | `#5E6878` | Axis ticks, move numbers |
| `--accent` | `#A9BCD6` | `#3F5A80` | Primary buttons, active bars, focus ring |
| `--accent-ink` | `#0A0E15` | `#F8F9FB` | Text inside `--accent` buttons |

- **Chessboard (both themes)**: `--board-light: #DADDE3`, `--board-dark: #5E7390`, `--board-highlight: rgba(216, 194, 122, 0.38)` (used exclusively on board squares).
- **Classifications**: Base dot stops (`#6FB09F` best/excellent, `#93B3AE` good, `#7B8798` book, `#D0A64E` inaccuracy, `#CF7C45` mistake, `#C0494A` blunder, `#9F93C4` missed win) plus darker `--class-*-text` stops on Frost (and `#D16263` blunder text on Midnight) so all text pairs achieve **>= 4.5:1** contrast (`check_contrast.py` passes `100%`).
- **Typography**: Self-hosted `Fraunces Variable` (`weight 500`, `opsz 72` on big stats), `Instrument Sans`, and `IBM Plex Mono` (`tabular-nums`); scale `12 / 13 / 15 / 17 / 22 / 30 / 44 px`.
- **Shape, Motion, Scrollbars & Autofill**: Border radii capped at `2px` controls / `4px` panels; `6px` custom scrollbars styled with `--line-strong`; `:-webkit-autofill` overrides to prevent white/yellow browser flashes in dark mode; `160ms` UI / `150ms` piece transitions honoring `prefers-reduced-motion`.
- **Responsive Breakpoints**: Left rail stacks horizontally at `<= 900px` ([AppShell.module.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/AppShell.module.css)); two-column workspaces (`Review`, `Patterns`, `Drills`, `Openings`, `Practice`) collapse to single column between `<= 900px..1080px` and stack grids at `<= 640px`.

### Styling Verification Findings
- Automated scan of `frontend/src/` confirmed **zero hardcoded legacy colors** outside `tokens.css` (plus JS fallback meta `theme-color` in `theme.ts` and [index.html](file:///d:/Coding%20Projects/Blunderproof/frontend/index.html) matching `#090C12` / `#F0F2F5`), no Tailwind, no gradients, no glassmorphism blur, and no emoji icons.
