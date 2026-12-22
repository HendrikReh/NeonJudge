# Match Formats, Built-In Benchmarks & GNU Backgammon CLI

NeonJudge normalizes every imported checkerplay into a canonical 26-slot `BoardState` (player-on-roll moving `24 → 1`), **XGID** (`turn = 1`), pip counts, match score (`away_player` / `away_opp` / `crawford`), cube state, and compact candidate list.

## Supported Match Formats

| Extension | Source Application | Native Engine Analysis | Parser Behavior |
| :--- | :--- | :--- | :--- |
| `.xg` | eXtreme Gammon | Embedded ply/rollout candidate moves, equities, & Win/G/BG % | Parses `RGMH` containers + `2560`-byte-aligned zlib `SaveRecord` & `EngineStructBestMoveRecord` structs (with `ActiveP` perspective swap, 0-based move decoding + legal-board resolution, `CubeEntry` ownership, and JSON export fallback) |
| `.sgf` | GNU Backgammon | Embedded `A[idx][mv E ver 3 ...]` analysis nodes | Bracket-aware SGF tokenizer, decodes GNUBG move coordinates, preserves Crawford/match state, and extracts candidate equities |
| `.mat` | Jellyfish Text | Moves & scores only (`analysis_source: none`) | Replays board state ply-by-ply from the opening position with Crawford lifecycle tracking |
| `.bgf` | BGBlitz | Embedded XML `<candidate>` or JSON evals | Decompresses gzip/zlib containers, parses XML or JSON match trees, and raises an actionable error on native Smile-binary `.bgf` files |

## Built-In Stratified Benchmarks & Sample Corpus

`sample_data/` ships with real tournament data and two ready-to-use 18-position stratified benchmarks (`6 train / 6 dev / 6 test`):

- **Real XG Blunders Benchmark v2 (`POST /api/benchmarks/seed-xg-v2`):** 18 authentic 13-point tournament checkerplay blunders extracted from **9 real eXtreme Gammon `.xg` matches** in `sample_data/` (2,884 XG-analyzed positions, 148 blunders `≥ 0.050`, 205 Crawford positions), balanced with 1 position per split across `Crawford`, `Bar Entry`, `Bear-off`, `Cubed`, `Doubles`, and `Midgame Contact`.
- **Stratified Benchmark v1 (`POST /api/benchmarks/seed-stratified`):** 18 GNU Backgammon 2-ply positions spanning `Opening`, `Blitz`, `Prime`, `Holding`, `Bear-off`, `Gammon-Go`, `Gammon-Save`, `Crawford`, and `DMP`.

Both can be loaded with one click under **Sample sets…** on the **Positions** page.

## Curated Move Picker Filters

When importing full matches, use the Move Picker filters to build high-signal Eval Sets without wading through routine rolls:

- **Hide forced moves:** Automatically skips positions with `legal_move_count <= 1`.
- **Contact only:** Focuses on complex contact/priming/blitz positions.
- **Error of at least (`equity_loss`):** Isolates costly errors (e.g. `≥ 0.050`) from analyzed `.xg`/`.sgf`/`.bgf` matches.

## Optional Local `gnubg -t` Auto-Analysis

For unanalyzed `.mat` or raw `.sgf` files, you can run in **Position-Only** mode immediately, or install GNU Backgammon locally:

```sh
brew install gnubg
```

When `gnubg` is available on `PATH` (or configured via `GNUBG_BIN` in `backend/.env`), the Move Picker displays **gnubg CLI: Ready** and enables one-click **Analyze w/ gnubg** per position to populate candidate equities and Win/Gammon/BG probabilities. Unit tests and CI builds never depend on local engine binaries.
