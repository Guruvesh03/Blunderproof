# Analysis Method

All objective evaluation numbers come from Stockfish (Stage 1) and pure deterministic functions in `backend/app/analysis/` (Stage 2). Stage 2 does not depend on how Stage 1 ran (native Stockfish binary or cached demo evaluations).

## 1. Win Probability

Given a centipawn score `cp` from the mover's perspective:

$$\text{win\%}(cp) = 50 + 50 \cdot \left(\frac{2}{1 + e^{-0.00368208 \cdot cp}} - 1\right)$$

Mate scores map to `100.0` (winning mate for mover) or `0.0` (losing mate / checkmate against mover). Exponents are clamped to `[-60, 60]` to prevent overflow (`backend/app/analysis/classify.py`).

## 2. Classification Thresholds

Let `loss = win%_before - win%_after` (mover's perspective).

| Classification | Rule |
|----------------|------|
| `book` | Position found in Lichess ECO data and game has not left book |
| `best` | Played move equals engine top move, or `loss < 0.5` |
| `excellent` | `loss < 2.0` |
| `good` | `loss < 5.0` |
| `inaccuracy` | `loss < 10.0` |
| `mistake` | `loss < 20.0` |
| `blunder` | `loss >= 20.0` |

Additional flags (do not alter base classification or accuracy):
- `missed_win`: `win%_before >= 80.0` and `win%_after <= 60.0` (non-book only).
- `highlight = "brilliant"` (`!!`): non-book; played move is top move or `loss <= 2.0`; `win%_before <= 80.0`; `win%_after >= 45.0`; best line net material delta over first 3 plies `<= -2`.
- `highlight = "great"` (`!`): non-book; played move equals engine top move; second-best move is at least `15.0` win% worse; `20.0 <= win%_before <= 80.0`.

## 3. Accuracy

Per-move accuracy (non-book moves only):

$$\text{acc}(\text{loss}) = \text{clamp}\left(103.1668 \cdot e^{-0.04354 \cdot \max(0, \text{loss})} - 3.1669,\; 0,\; 100\right)$$

Game accuracy is the arithmetic mean of a player's non-book move accuracies.

## 4. Game Phase

- `endgame`: combined non-pawn material of both sides `<= 24` (`N=3, B=3, R=5, Q=9`).
- `opening`: plies `1–20` (if not already endgame).
- `middlegame`: otherwise.

## 5. Blunder Taxonomy

Assigned to the user's moves classed `inaccuracy`, `mistake`, or `blunder` (first match wins):

1. `missed_mate` — forced mate lost.
2. `hung_piece` — mover's piece left or moved where it can be captured for net material gain.
3. `ignored_threat` — opponent's prior move newly attacked a piece, left unresolved, losing material within 2 plies.
4. `missed_capture` — engine top move wins material the mover did not take.
5. `walked_into_tactic` — opponent's best reply creates a `fork`, `pin`, `skewer`, or `discovered_attack`.
6. `back_rank` — king trapped on back rank with rook/queen threat.
7. `king_safety` — multiple attackers aimed at the king zone.
8. `other` — fallback for positional/unclassified losses.

`time_pressure` (`clock_remaining_ms / (base_seconds * 1000) < 0.10`) is stored as a separate boolean flag in `facts_json`.

## 6. Worked Example (Real Demo Game)

Taken directly from `data/demo.db` (seeded from `demo/demo_games.json.gz`):

- **Game**: Game `#6` — Modern Defense (`B06`), You played White (game accuracies: White `89.96%`, Black `88.63%`).
- **Move**: Ply `27` (`14. Bh4`), phase `middlegame`.
- **Evaluations (White perspective)**: `+513 cp` before → `-624 cp` after.
- **Win% (White's view)**:
  - Before: `86.86%`
  - After: `9.13%`
  - Loss: `86.86 - 9.13 = 77.73` win%
- **Classification**: `loss >= 20.0` → **`blunder`** (also sets `missed_win = true`, since `before >= 80` and `after <= 60`).
- **Move accuracy**: `clamp(103.1668 * exp(-0.04354 * 77.73) - 3.1669, 0, 100)` → **`0.33`**.
- **Taxonomy**: **`hung_piece`**.
- **Deterministic template**: *"Instead of Bh4 (-6.24), Qxg6+ preserved a winning position."*
