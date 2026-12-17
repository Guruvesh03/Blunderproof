# Blunderproof: Design direction: "The Study"
A quiet private study at night: walnut, brass, paper, ink. It should feel like a well-typeset chess
book that happens to be interactive, not like a SaaS dashboard.

## Principles
1. Editorial, not corporate. Typography does the work that boxes and gradients usually do.
2. Density is the ornament. Real data, real tables, tabular numerals. No filler.
3. Restraint. One accent (brass). Semantic colors are muted. Almost nothing animates.
4. The board is the hero. Everything else supports it.

## Tokens (CSS custom properties, defined once in src/styles/tokens.css)
Dark theme "Walnut" (default):
--bg #151210  --surface #1C1815  --surface-2 #231E1A  --line #2F2924  --line-strong #40382F
--ink #EBE3D3  --ink-muted #A59C8C  --ink-faint #756D60  --accent #C9A55C  --accent-ink #1A1510
Light theme "Paper":
--bg #F3EDE1  --surface #FAF6EC  --surface-2 #EFE8DA  --line #DDD3C0  --line-strong #C9BDA5
--ink #221D17  --ink-muted #6A6254  --ink-faint #9A917F  --accent #8A6A24  --accent-ink #FAF6EC
Board: light squares #DCCBA6, dark squares #8B6A49. Last-move highlight: accent at 30% opacity.
Move classification colors (muted, same in both themes):
best/excellent #8AA68A, good #A8B59A, book #8C8272, inaccuracy #D2A24A, mistake #CC7A3E,
blunder #B8433F, missed win #5E8EA6.

## Type (self-hosted through @fontsource packages, no external CDN)
Display: Fraunces (variable). Page titles, big statistics, move names in the explanation panel.
UI/body: Instrument Sans. Data/numerals: IBM Plex Mono (eval, clocks, move numbers, tables with
font-variant-numeric: tabular-nums).
Scale (px): 12 / 13 / 15 / 17 / 22 / 30 / 44. Section labels: 11px, uppercase, letter-spacing 0.08em,
ink-muted. Headings: Fraunces, letter-spacing -0.01em, never bold-black; weight 500-600.

## Shape and surface
Radius 2px for controls, 4px max for panels. 1px hairline borders. No shadows except one soft shadow on
modals/popovers. No gradients, no glassmorphism, no blur, no glow, no neon, no colored drop shadows.
Spacing scale 4/8/12/16/24/32/48/64. Content max-width 1360px.

## Layout
Slim left rail with text labels (Games, Patterns, Drills, Openings, Settings) in small caps; wordmark
"Blunderproof" in Fraunces at the top of the rail. Asymmetric, editorial page layouts. Review screen:
eval bar (6px, hairline) + board dominant on the left, 380-420px column on the right (move list on top,
explanation below), eval graph under the board. Stacks cleanly on mobile.

## Components
Buttons: primary = solid accent with accent-ink text; secondary = 1px line-strong outline. Tags are
plain text with a small colored dot, never filled pills. Tables have hairline row separators, no zebra.
Stats: large Fraunces number + small-caps label. Tabs: underline style. Tooltips: surface-2 with a
hairline. Focus ring: 2px accent, offset 2px. Contrast >= 4.5:1 for text.
Charts (recharts): 1.5px lines, no gridlines except a faint baseline, direct labels instead of legends
where possible, mono axis labels, muted palette, error moments marked with small dots.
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
Purple/blue gradients; glass cards; three-icon feature grids; hero banners with a gradient headline;
rounded-full pills everywhere; emoji as icons; generic Inter-on-white dashboards; identical rounded-2xl
cards stacked everywhere; decorative blobs; excessive shadows; default component-library looks.
