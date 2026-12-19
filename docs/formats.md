# Match Formats & Optional GNU Backgammon CLI

NeonJudge normalizes every imported checkerplay into a canonical 26-slot `BoardState`, **XGID**, pip counts, match score (`away_player` / `away_opp` / `crawford`), cube state, and ordered candidate list.

## Supported Match Formats

| Extension | Source Application | Native Engine Analysis | Parser Behavior |
| :--- | :--- | :--- | :--- |
| `.xg` | eXtreme Gammon | Embedded ply/rollout candidate moves & equities | Parses `RGMH` + zlib `SaveRecord` binary chunks (plus JSON XG export fallback) |
| `.sgf` | GNU Backgammon | Optional embedded `A[...]` analysis nodes | Parses SGF trees, decodes GNUBG move letters, and extracts embedded candidate equities |
| `.mat` | Jellyfish Text | Moves & scores only (`analysis_source: none`) | Replays board state ply-by-ply from the opening position |
| `.bgf` | BGBlitz | Optional embedded XML `<candidate>` evals | Decompresses gzip/zlib containers, parses XML match trees (with text fallback) |

## Curated Move Picker Filters

When importing full matches, use the Move Picker filters to build high-signal Eval Sets without wading through routine rolls:

- **Hide forced moves:** Automatically skips positions with `legal_move_count <= 1`.
- **Contact only:** Focuses on complex contact/priming/blitz positions.
- **Min blunder (`equity_loss`):** Isolates costly errors from analyzed `.xg`/`.sgf`/`.bgf` matches.

## Optional Local `gnubg -t` Auto-Analysis

For unanalyzed `.mat` or raw `.sgf` files, you can run in **Position-Only** mode immediately, or install GNU Backgammon locally:

```sh
brew install gnubg
```

When `gnubg` is available on `PATH`, the Move Picker displays **gnubg CLI: Ready** and enables one-click **Analyze w/ gnubg** per position to populate candidate equities and Win/Gammon/BG probabilities.
