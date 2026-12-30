# Design Refresh: Midnight steel & Frost

## What was built

- **Updated `docs/DESIGN.md`**: Renamed design direction to `"Midnight steel"`, replaced all Walnut/Paper/Obsidian/Ivory/brass/champagne/"The Study" mentions and color tokens, kept typography, spacing, motion, voice, and banned lists, and added the `"Alternate palettes"` reference section (`"Obsidian"`, `"Forest noir"`).
- **Single-source CSS tokens (`frontend/src/styles/tokens.css`)**:
  - Default dark theme `"Midnight steel"` (`--bg #090C12`, `--surface #0F141C`, `--surface-2 #151B26`, `--line #1D2531`, `--line-strong #2A3545`, `--ink #E9ECF2`, `--ink-muted #98A3B3`, `--ink-faint #788498`, `--accent #A9BCD6`, `--accent-ink #0A0E15`) and light theme `"Frost"` (`--bg #F0F2F5`, `--surface #F8F9FB`, `--surface-2 #E8EBF0`, `--line #D5DAE2`, `--line-strong #BCC4D0`, `--ink #11151B`, `--ink-muted #4E5868`, `--ink-faint #5E6878`, `--accent #3F5A80`, `--accent-ink #F8F9FB`), each setting `color-scheme`.
  - Slate-blue board (`#DADDE3` / `#5E7390`), `--board-highlight` (`rgba(216, 194, 122, 0.38)`), `--board-legal-dot` (`rgba(9, 12, 18, 0.28)`), base classification dots (`--cls-*`), per-theme `--class-*-text` stops, and `@media print` Frost overrides.
- **Theme state & legacy migration (`frontend/src/lib/theme.ts`, `SettingsPage.tsx`, `AppShell.tsx`, `App.tsx`)**: Renamed themes to `"midnight"` and `"frost"`, mapped legacy `"walnut"`, `"paper"`, `"obsidian"`, and `"ivory"` saved values seamlessly, updated `meta[name="theme-color"]` dynamically, and paired the wordmark with the checker-corner SVG mark and `frontend/public/favicon.svg`.
- **Signature details & sweep**: Applied `::selection` (`25%` accent), thin `--line-strong` scrollbars, 5px accent square section-label markers (`all-small-caps`), Fraunces `font-variation-settings: "opsz" 72, "SOFT" 0, "WONK" 0` on display headlines/stats, dark `<select>` / `-webkit-autofill` rules, 2px left `--accent` bar on selected moves, `EvalBar` (`--ink` / `--bg`), `AreaChart` graphs with 1.5px `--ink` lines and 8% `--accent` fills, contrasting board notation styles, and removed every legacy hex color across TSX/CSS.
- **WCAG contrast checker (`scripts/check_contrast.py`)**: Parses `tokens.css` directly and verifies `>= 4.5:1` for text pairs and `>= 3.0:1` for dots/lines. Minimal adjustments applied vs. prompt draft: `--ink-faint` `#748094` -> `#788498` (Midnight steel, reaches `4.56` on `--surface-2`), `--ink-faint` `#66707F` -> `#5E6878` (Frost, reaches `4.71` on `--surface-2`), `--class-blunder-text` `#D16263` on Midnight steel (`4.96` on `--surface`), plus Frost `--cls-best`/`--cls-good`/`--cls-inaccuracy`/`--cls-missed-win` deepened minimally so Frost dots pass `>= 3.0:1`.

## Contrast verification table (`scripts/check_contrast.py`)

### Midnight steel
| Token | Background | Pair | Ratio | Min | Status |
|---|---|---|---|---|---|
| `--ink` | `--bg` / `--surface` / `--surface-2` | `#E9ECF2` | 16.54 / 15.60 / 14.59 | 4.5 | PASS |
| `--ink-muted` | `--bg` / `--surface` / `--surface-2` | `#98A3B3` | 7.67 / 7.23 / 6.76 | 4.5 | PASS |
| `--ink-faint` | `--bg` / `--surface` / `--surface-2` | `#788498` | 5.18 / 4.88 / 4.56 | 4.5 | PASS |
| `--accent` / `--accent-ink` | `--bg` / `--accent` | `#A9BCD6` / `#0A0E15` | 10.11 / 9.99 | 4.5 | PASS |
| `--class-*-text` | `--surface` | best `7.38`, good `8.18`, book `5.07`, inaccuracy `8.13`, mistake `5.82`, blunder `4.96`, missed-win `6.55` | >= 4.96 | 4.5 | PASS |
| `--cls-*` dots | `--surface` | best `7.38`, good `8.18`, book `5.07`, inaccuracy `8.13`, mistake `5.82`, blunder `3.78`, missed-win `6.55` | >= 3.78 | 3.0 | PASS |

### Frost
| Token | Background | Pair | Ratio | Min | Status |
|---|---|---|---|---|---|
| `--ink` | `--bg` / `--surface` / `--surface-2` | `#11151B` | 16.33 / 17.38 / 15.32 | 4.5 | PASS |
| `--ink-muted` | `--bg` / `--surface` / `--surface-2` | `#4E5868` | 6.41 / 6.83 / 6.02 | 4.5 | PASS |
| `--ink-faint` | `--bg` / `--surface` / `--surface-2` | `#5E6878` | 5.02 / 5.35 / 4.71 | 4.5 | PASS |
| `--accent` / `--accent-ink` | `--bg` / `--accent` | `#3F5A80` / `#F8F9FB` | 6.27 / 6.68 | 4.5 | PASS |
| `--class-*-text` | `--surface` | best `5.98`, good `6.36`, book `6.55`, inaccuracy `5.68`, mistake `6.47`, blunder `7.13`, missed-win `7.54` | >= 5.68 | 4.5 | PASS |
| `--cls-*` dots | `--surface` | best `3.56`, good `3.97`, book `3.46`, inaccuracy `3.49`, mistake `3.01`, blunder `4.64`, missed-win `4.13` | >= 3.01 | 3.0 | PASS |

## Known issues

- Live Chrome DevTools inspection (`chrome://inspect/#remote-debugging`) could not connect (`DevToolsActivePort` absent on host) and remains pending user verification in Chrome across themes/viewports.
