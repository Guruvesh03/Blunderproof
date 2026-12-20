# Screenshots

Live browser automation (`DevToolsActivePort` / Playwright Chromium) was not available in the release environment, so real PNG screenshots were **not** fabricated.

Capture them locally against the anonymized demo database (`data/demo.db`) using:

```bash
pip install playwright
playwright install chromium
python scripts/capture_screenshots.py
```

Expected files (1440×900, Midnight steel theme, each optimized under 400 KB):

| File | Route / state |
|------|---------------|
| `docs/screenshots/games.png` | `/games` (list of 20 demo games) |
| `docs/screenshots/review.png` | `/games/1` (mistake selected with best-move arrow and top 3 lines) |
| `docs/screenshots/focus-mode.png` | `/games/1?focus=1` (Focus mode layout) |
| `docs/screenshots/patterns.png` | `/patterns` (recurring blunder patterns & charts) |
| `docs/screenshots/drills.png` | `/drills` (active timed drill prompt) |
| `docs/screenshots/openings.png` | `/openings` (ECO catalog explorer) |
| `docs/screenshots/practice.png` | `/practice` (opening practice setup / session) |
| `docs/screenshots/settings.png` | `/settings` (no API keys visible) |
