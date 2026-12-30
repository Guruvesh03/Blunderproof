# Screenshots

All eight `1440×900` Midnight steel screenshots are captured directly from the running app against the anonymized 20-game demo database (`data/demo.db`) with `STOCKFISH_PATH=""` and blank `CHESSCOM_USERNAME` / LLM keys.

| File | Route / state | Size |
|------|---------------|------|
| `docs/screenshots/games.png` | `/games` (list of 20 demo games) | ~114 KB |
| `docs/screenshots/review.png` | `/games/1` (`7... Nxa2` blunder selected with `Nd3+` best-move arrow and Review Summary) | ~133 KB |
| `docs/screenshots/focus-mode.png` | `/games/1?focus=1` (edge-to-edge Focus mode, `7... Nxa2` selected) | ~112 KB |
| `docs/screenshots/patterns.png` | `/patterns` (recurring blunder patterns & taxonomy bars) | ~102 KB |
| `docs/screenshots/drills.png` | `/drills` (active timed drill prompt) | ~117 KB |
| `docs/screenshots/openings.png` | `/openings` (ECO catalog explorer & fit picks) | ~132 KB |
| `docs/screenshots/practice.png` | `/practice` (opening practice targets & setup) | ~156 KB |
| `docs/screenshots/settings.png` | `/settings` (blank username, no active LLM keys) | ~81 KB |

Visual inspection during capture caught and fixed a CSS containing-block bug in `frontend/src/styles/motion.css`: `.bp-page-enter` used `animation-fill-mode: both` with `transform`, which trapped `FocusShell`'s `position: fixed` inside `<main>`. Changing it to `backwards` clears the transform after entrance so Focus mode fills the viewport cleanly.

## Re-capturing Locally

To regenerate screenshots with Playwright:

```bash
pip install playwright
playwright install chromium
python scripts/capture_screenshots.py
```

Also generated in `docs/assets/`:
- `docs/assets/social-preview.png` (`1280×640`, rendered from `social-preview.svg`)
- `docs/assets/demo.gif` (`960×600`, looping 7-frame walkthrough across Games, Review, Focus mode, Patterns, Drills, Openings, and Practice, ~329 KB)
