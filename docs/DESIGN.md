# Blunderproof: Design direction: "Midnight steel"
Near-black with a faint steel-blue undertone, cool ivory text, one pale steel accent, a slate-blue
board as the only real color, instrument-panel precision (hairlines, small caps, tabular mono
numerals). Nothing brown, warm, glassy, gradient-based or generic.

## Principles
1. Editorial and instrument-like. Typography, hairlines, and alignment do the work boxes and gradients usually do.
2. Density is the ornament. Real data, real tables, tabular numerals. No filler.
3. Restraint. One pale steel accent. Semantic colors are muted and distinct. Almost nothing animates.
4. The board is the hero. Everything else supports it.

## Tokens (CSS custom properties, defined once in src/styles/tokens.css)
Dark theme "Midnight steel" (default):
--bg #090C12  --surface #0F141C  --surface-2 #151B26  --line #1D2531  --line-strong #2A3545
--ink #E9ECF2  --ink-muted #98A3B3  --ink-faint #748094 (WCAG-adjusted in tokens.css if needed)
--accent #A9BCD6  --accent-ink #0A0E15

Light theme "Frost":
--bg #F0F2F5  --surface #F8F9FB  --surface-2 #E8EBF0  --line #D5DAE2  --line-strong #BCC4D0
--ink #11151B  --ink-muted #4E5868  --ink-faint #66707F (WCAG-adjusted in tokens.css if needed)
--accent #3F5A80  --accent-ink #F8F9FB

Board (both themes): light squares #DADDE3, dark squares #5E7390.
--board-highlight (last move and selected square): rgba(216,194,122,0.38), used only on the board.
Legal-move dots: near-black at 28%. Best-move arrow: the "best" classification color.

Move classification (base / dot stops):
best/excellent #6FB09F, good #93B3AE, book #7B8798, inaccuracy #D0A64E, mistake #CF7C45,
blunder #C0494A, missed win #9F93C4.
Per-theme `--class-*-text` stops provide >= 4.5:1 text contrast on `--surface`.

## Type (self-hosted through @fontsource packages, no external CDN)
Display: Fraunces (variable). Page titles, move names in the explanation panel, and big statistics
(`font-variation-settings: "opsz" 72, "SOFT" 0, "WONK" 0`).
UI/body: Instrument Sans. Data/numerals: IBM Plex Mono (eval, clocks, move numbers, tables with
`font-variant-numeric: tabular-nums`).
Scale (px): 12 / 13 / 15 / 17 / 22 / 30 / 44.
Section labels: 11px, small caps, letter-spacing 0.08em, `--ink-muted`, preceded by a 5px `--accent` square.
Headings: Fraunces, letter-spacing -0.01em, never bold-black; weight 500-600.

## Shape and surface
Radius 2px for controls, 4px max for panels. 1px hairline borders. No shadows except one soft shadow on
modals/popovers. No gradients, no glassmorphism, no blur, no glow, no neon, no colored drop shadows.
Spacing scale 4/8/12/16/24/32/48/64. Content max-width 1360px.

## Layout
Slim left rail with text labels (Games, Patterns, Drills, Openings, Settings) in small caps; wordmark
"Blunderproof" in Fraunces (weight 500, slight tracking) paired with a geometric checker-corner mark in
`--accent` and `--line-strong` (matching the SVG favicon). Asymmetric, editorial page layouts.
Review screen: eval bar (6px, `--ink` over `--bg`, hairline border) + board (1px `--line-strong` border,
10px mono coordinates) dominant on the left, 380-420px column on the right (move list with 2px `--accent`
left bar on selection, explanation below), eval and clock graphs under the board. Stacks cleanly on mobile.

## Components
Buttons: primary = solid `--accent` with `--accent-ink` text; secondary = 1px `--line-strong` outline.
Tags are plain text with a small colored dot, never filled pills. Tables have hairline row separators,
header rows separated by hairlines, no zebra striping. Stats: large Fraunces number + small-caps label.
Tabs: underline style. Tooltips: `--surface-2` with a hairline. Focus ring: 2px `--accent`, offset 2px.
`::selection`: `--accent` at 25%. Scrollbars: thin with `--line-strong`. Print view always uses Frost.
Contrast >= 4.5:1 for text, >= 3:1 for dots and lines.
Charts (recharts): 1.5px `--ink` lines, 8% `--accent` area fill, faint midline, no gridlines, mono axis
labels, error moments marked with classification dots.
Icons: minimal inline SVG, 1.5px stroke, used sparingly. NEVER emoji. Piece set: an open-licensed set
isolated behind a PieceSet module so it can be swapped; record the license and attribution in README.

## Motion
140-180ms ease-out. Piece slide 150ms. Fades only. No bounce, parallax, confetti or skeleton shimmer
theatrics. Respect prefers-reduced-motion.

## Voice
Dry, precise, coach-like. Plain sentences, no slogans. No exclamation marks, no emoji, no "Oops",
"Unlock", "Supercharge", "Elevate", "Seamless". Empty states say what happened and what to do next.
Section names: Games, Review, Patterns, Drills, Openings, Settings.

## Banned (these make it look generated)
Purple/blue gradients; warm brown leftovers; glass cards; three-icon feature grids; hero banners with a
gradient headline; rounded-full pills everywhere; emoji as icons; generic Inter-on-white dashboards;
identical rounded-2xl cards stacked everywhere; decorative blobs; excessive shadows; default component-library looks.

## Alternate palettes (stored for reference, do not apply)
"Obsidian": dark --bg #0A0C0D --surface #101315 --surface-2 #161A1D --line #20262A --line-strong #30393E
--ink #EDEAE3 --ink-muted #A0A6A6 --ink-faint #78817F --accent #CDBB8A; board #E3DECF / #6B8379.
"Forest noir": dark --bg #090D0B --surface #0F1512 --surface-2 #151C18 --line #1D2722 --line-strong #2A3830
--ink #E8EAE3 --ink-muted #9AA59D --ink-faint #728079 --accent #C2A66B; board #DDD9C4 / #587A62.
