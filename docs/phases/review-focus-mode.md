# Review Focus Mode & Auto-Play Scroll Fix

Branch: `review-focus-mode` (from `review-parity` at `8a0a03f` so Review Parity auto-play, key moments, engine lines, and review summary are preserved intact).

## Root Cause (Part 1: Auto-Play Page-Scroll Bug)

1. **Primary cause**: `frontend/src/pages/ReviewPage.tsx` called `selectedCellRef.current?.scrollIntoView({ block: "nearest", behavior: ... })` inside a `useEffect([selectedPly])` hook on every ply change. Because the `Moves` table sits below the `Review summary` block in the right column (aligned vertically with the graphs under the board), `scrollIntoView` scrolled the **entire document (`window.scrollY`)** down toward the graphs during auto-play.
2. **Secondary cause**: `PracticeGameView.tsx` had the same `activeMoveBtnRef.current?.scrollIntoView(...)` call.
3. **Keyboard guard gap**: The `Space` handler in `ReviewPage.tsx` called `preventDefault()` even when a `<button>` had focus (risking double-handling Space alongside button activation).
4. **Graph check**: Neither `EvalGraph.tsx` nor `ClockGraph.tsx` calls `.focus()` or `scrollIntoView()`.

## Changes

### Part 1 — Scroll Fix, Sticky Board, and Tests
- Added [scroll.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/scroll.ts):
  - `scrollRowWithin(container, row)`: computes vertical offset relative to `container` and updates **only** `container.scrollTop` (nearest alignment, no smooth jump, never calls `scrollIntoView`, never touches `window.scrollY`).
  - `handleReviewKeyDown(event, opts)`: calls `preventDefault()` on handled keys (`Space`, `ArrowLeft`, `ArrowRight`, `Home`, `End`, `N`, `P`, `F`, `Z`, `Escape`) only when the target is not an `input`, `textarea`, `select`, or `contenteditable`; ignores `Space` when a `<button>` (or `role="button"`) has focus; handles `Escape` by exiting browser Fullscreen first, then Focus mode, then line Preview.
- Replaced `scrollIntoView` with `scrollRowWithin` in both `ReviewPage.tsx` and `PracticeGameView.tsx`.
- Made `.boardColumn` `position: sticky; top: 16px; align-self: start;` on desktop in normal Review layout (`ReviewPage.module.css`).
- Added `vitest`, `jsdom`, and `@testing-library/react` as `devDependencies` with `"test": "vitest run"` and [vitest.config.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/vitest.config.ts).
- Added [scroll.test.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/scroll.test.ts) (7 unit tests covering `scrollRowWithin` downward/upward/no-op, `preventDefault`, editable targets, focused button `Space`, and `Escape` priority).

### Part 2 — Reusable FocusShell & Focus Mode
- Added [focusMode.ts](file:///d:/Coding%20Projects/Blunderproof/frontend/src/lib/focusMode.ts): `localStorage` persistence (`bp_focus_mode`), `?focus=1` URL param helper, first-entry `"Esc to exit"` hint flag (`bp_focus_hint_seen`), and `toggleDocumentFullscreen(target)`.
- Added reusable layout-only [FocusShell.tsx](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/FocusShell.tsx) and [FocusShell.module.css](file:///d:/Coding%20Projects/Blunderproof/frontend/src/components/FocusShell.module.css):
  - Tokens only, hairlines, no shadows, no gradients, transitions `<= 150ms`, respects `prefers-reduced-motion`.
  - Desktop (`>= 900px`): `position: fixed; inset: 0; height: 100dvh; overflow: hidden;` with `60fr / 40fr` (min `360px` right column), `--board-size: min(calc(60vw - 72px), calc(100dvh - 196px))`.
  - Narrow (`< 900px`): full-width board on top, controls below, internally scrolling panels underneath inside `100dvh`, zero horizontal scroll.
- Integrated `FocusShell` on:
  - **ReviewPage**: header strip (opponent, result, opening, date), player strips with clocks, `EvalBar` + board, full control bar (`First`, `Prev`, `Play/Pause`, `Next`, `Last`, speed selector, `Flip`, `"?"` keyboard hints popover, `Fullscreen`, `Exit`), pinned explanation panel, internally scrolling tabs (`Moves`, `Key moments`, `Lines`, `Summary`), and pinned compact `116px` `EvalGraph` with `Eval | Clock` toggle.
  - **DrillsPage**: minimal Focus wrapper (`Focus` button, `Z` / `Esc`, `Fullscreen`, `Exit`).
  - **PracticeGameView**: minimal Focus wrapper (`Focus` button, `Z` / `Esc`, `Fullscreen`, `Exit`) + `scrollRowWithin` fix.
- Extended `EvalGraph` and `ClockGraph` with optional `height` and `compact` props.

## Verification

- `cd frontend && npm test`: **PASS** (1 test file, 7/7 tests in 23ms).
- `cd frontend && npm run build`: **PASS** (`tsc -b && vite build`, built in 14.90s).
- `python scripts/check_contrast.py`: **PASS** (Midnight steel & Frost).

## Known Issues

- **Live browser visual check**: Chrome DevTools remote debugging (`DevToolsActivePort`) was unavailable in this environment, so visual checks at `1440x900`, `1280x720`, `1920x1080`, and `390x844` in both themes should be confirmed locally.
- **OpeningsPage drills**: Inline course drill boards inside `OpeningsPage` were left as-is to keep changes minimal; `DrillsPage` and `PracticeGameView` adopt `FocusShell`.
