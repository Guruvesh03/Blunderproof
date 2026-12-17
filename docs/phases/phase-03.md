# Phase 3: Frontend Design System, Games Page, and Review Screen

## What was built
- **Design system ("The Study")**:
  - `src/styles/tokens.css`: exact CSS custom properties for Walnut (dark default) and Paper (light alternative) themes, board square tokens (`#DCCBA6` / `#8B6A49`), last-move accent highlight (30% opacity), muted move classification colors, typography scale, radius (`2px` controls / `4px` panels), spacing scale, and motion timings (`140–180ms`).
  - `src/styles/global.css` & `src/main.tsx`: self-hosted `@fontsource-variable/fraunces`, `@fontsource/instrument-sans`, and `@fontsource/ibm-plex-mono` (no external CDNs), tabular numerals, 2px accent focus rings, and `prefers-reduced-motion` support.
  - `src/lib/theme.ts`: theme persistence in `localStorage`.
- **Typed API client & Vite proxy**:
  - `vite.config.ts` proxies `/api` to `http://127.0.0.1:8000`.
  - `src/lib/api.ts` types all existing Phase 1–2 endpoints (`/health`, `/settings`, `/sync`, `/games/import-pgn`, `/games`, `/games/{id}`, `/games/{id}/analyze`, `/analyze/recent`, `/jobs`, `/eval`).
- **App shell & placeholder routes**:
  - `src/components/AppShell.tsx`: slim left rail with Fraunces `"Blunderproof"` wordmark, small-caps navigation (`Games`, `Patterns`, `Drills`, `Openings`, `Settings`), and theme switcher; collapses to a compact top bar under `900px`.
  - `src/pages/PlaceholderPage.tsx`: `/patterns`, `/drills`, and `/openings` routes with plain empty-state copy explaining which phase implements each section.
- **Settings page (`src/pages/SettingsPage.tsx`)**:
  - Configures Chess.com username, recent games limit, default time class, rating label, and Walnut/Paper theme toggle.
- **Games page (`src/pages/GamesPage.tsx`)**:
  - Editorial table (`Date`, `Opponent`, `Side` square, `Result`, `Opening`, `Accuracy`, `Status` dot + text, per-row `Analyze`), filters (`time_class`, `color`, `result`, `status`), pagination, `Sync from chess.com`, collapsible `Import PGN` (paste or `.pgn` file drop), and `Analyze recent N` with live `/api/jobs` polling.
- **Review screen (`src/pages/ReviewPage.tsx`)**:
  - `PieceSet` (`src/components/PieceSet.tsx`) isolating `react-chessboard` `defaultPieces` (MIT).
  - `ChessBoardView`: token board colors, last-move highlight, mono coordinates inside the board, `150ms` piece animation, flip (`F`), and accent best-move arrow shown only for inaccuracies, mistakes, and blunders.
  - `EvalBar`: thin `6px` vertical eval bar beside the board with mono evaluation readout, flipping cleanly with orientation.
  - Player strips above and below the board with player names, ratings, and remaining clock at the selected ply in mono.
  - Transport buttons + keyboard navigation (`ArrowLeft`, `ArrowRight`, `Home`, `End`, `F`).
  - Two-column SAN move list with selected-move highlight, quiet `?!` / `?` / `??` markers only for inaccuracy and worse, and muted `book` marker.
  - `EvalGraph` (`recharts`): 1.5px White win% line under the board, faint 50% midline, selected-ply vertical marker, clickable points, and dots marking mistakes/blunders.
  - Explanation panel: Fraunces move heading, classification + missed-win dot tags, `before -> after` eval in mono, `"Engine prefers: <best SAN>"` + PV SAN line, plain fallback summary, and `"Analyze this game"` CTA for unanalyzed games.

## Files
- `frontend/package.json`, `frontend/tsconfig.json`, `frontend/tsconfig.node.json`, `frontend/vite.config.ts`, `frontend/index.html`
- `frontend/src/vite-env.d.ts`, `frontend/src/main.tsx`, `frontend/src/App.tsx`
- `frontend/src/styles/tokens.css`, `frontend/src/styles/global.css`
- `frontend/src/lib/api.ts`, `frontend/src/lib/theme.ts`, `frontend/src/lib/chessFormat.ts`
- `frontend/src/components/AppShell.tsx`, `frontend/src/components/AppShell.module.css`
- `frontend/src/components/PieceSet.tsx`, `frontend/src/components/ChessBoardView.tsx`, `frontend/src/components/Icons.tsx`
- `frontend/src/components/EvalBar.tsx`, `frontend/src/components/EvalBar.module.css`
- `frontend/src/components/EvalGraph.tsx`, `frontend/src/components/EvalGraph.module.css`
- `frontend/src/pages/GamesPage.tsx`, `frontend/src/pages/GamesPage.module.css`
- `frontend/src/pages/ReviewPage.tsx`, `frontend/src/pages/ReviewPage.module.css`
- `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/SettingsPage.module.css`
- `frontend/src/pages/PlaceholderPage.tsx`, `frontend/src/pages/PlaceholderPage.module.css`
- `README.md`, `docs/ROADMAP.md`, `docs/phases/phase-03.md`

## How to run
1. Start the backend from `backend/`:
   `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
2. Start the frontend from `frontend/`:
   `npm.cmd run dev`
3. Open `http://127.0.0.1:5173`.

## How to verify
1. Run `npm.cmd run build` in `frontend/` and confirm `tsc -b && vite build` succeeds with zero TypeScript errors.
2. Open `http://127.0.0.1:5173/games`, confirm the Opera Game appears, click it to open `/games/1`, and step through moves with arrow keys, `Home`/`End`, `F`, and eval graph clicks.
3. Verify Walnut/Paper theme switching in the left rail and on `/settings`, and inspect desktop (`1440x900`) and mobile (`390x844`) layouts for zero horizontal scroll.

## Deviations
- `phase-03-ui` was branched from `main` and fast-forward merged with `phase-02-engine` because Phases 1 and 2 have not yet been merged into `main`.
- Used `@fontsource-variable/fraunces` (`5.3.2`) for the variable Fraunces font alongside `@fontsource/instrument-sans` (`5.3.1`) and `@fontsource/ibm-plex-mono` (`5.3.2`).
- Installed `react-chessboard` `5.12.4`, which uses an `options={{ ... }}` prop API and exports `defaultPieces` for the `PieceSet` wrapper.

## Known issues
- Live Chrome DevTools browser inspection (`1440x900` and `390x844`) could not connect in this session because Chrome remote debugging (`DevToolsActivePort`) was not active on the host; HTTP serving (`200 OK`) and Vite `/api` proxying (`/api/health`, `/api/games/1`) were verified against the running dev servers, and layout/DESIGN.md compliance was audited statically.

## What the next phase must know
- `ReviewPage.tsx` already displays `best_line_json` and `buildFallbackSentence(move)` in the explanation panel; Phase 4 can extend that panel directly with structured facts, `blunder_category`, templated explanations, what-if board mode (using `api.evaluatePosition`), and PGN export.
- `PieceSet.tsx` and `tokens.css` are the single sources of truth for piece rendering and theme tokens across all upcoming pages (`Patterns`, `Drills`, `Openings`).
