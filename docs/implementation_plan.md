# Implementation Plan — Backgammon LLM Checkerplay Evaluator (Hamel Evals FAQ Aligned)

Executable plan implementing [design_and_architecture_spec.md](design_and_architecture_spec.md).

---

## Key Hamel-Aligned Architecture Updates

| Area | Implementation Detail |
| :--- | :--- |
| **Verdicts & Metrics** | Replace 1–5 Likert scales with binary **`PASS` / `FAIL`** verdicts, binary Gold Key Concept sub-checks, and **`Blocker Pass-All %` / `Full Pass-All %`** with per-check drilldown. |
| **Deterministic Code Evals** | `backend/app/evals/code_checks.py` automatically runs all 9 checks (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`) on every generated or externally imported LLM response before saving and stores structured pass/fail evidence. |
| **Open Coding → Axial Coding** | `ResponseReview` captures binary `verdict` (`pass`/`fail`), `open_coding_note` (first/primary failure journal), `non_model_issue` flag (prompt/UX bugs), `failure_mode_ids` (from emergent taxonomy), and `InlineAnnotation` spans. New `FailureMode` ORM table (`code`, `name`, `definition`, `severity: blocker | tolerable`) + `/api/taxonomy` router with assisted open-note clustering. |
| **Trace Filtering & Triage** | Review session API supports filtering/sorting by `code_eval_failed_first`, `unreviewed_first`, `human_failed`, keyword search, and progress toward the 30-trace Open Coding milestone. |
| **TPR / TNR & Dataset Splits** | `BenchmarkItem.dataset_split` (`train` / `dev` / `test`) + Analytics TPR/TNR endpoint validating automated code evaluators against human `FAIL` (error positive) / `PASS` (negative) labels with disagreement inspection. |
| **Narrative Report Export** | `/api/export/session/{id}/narrative.md` produces a concrete Hamel-style Error Analysis Findings Report (top failure modes, frequencies, verbatim quotes & notes, model/representation breakdown, next fixes). |

---

## Backend Module Additions & Updates

1. `backend/app/db/models.py` & `schemas.py`:
   - Add `dataset_split` (`train` | `dev` | `test`) to `BenchmarkItem`.
   - Add `code_eval_json` and `code_eval_passed` to `LLMResponse`.
   - Add `FailureMode` table (`id`, `benchmark_id`, `code`, `name`, `definition`, `severity`, `created_at`).
   - Update `ResponseReview` to store `verdict` (`pass` | `fail` | `null`), `open_coding_note`, `first_failure_summary`, `non_model_issue` (`bool`), `failure_mode_ids_json`, `checked_concepts_json`, `rank_order`, `reviewed_at`.
2. `backend/app/evals/code_checks.py`:
   - Deterministic regex + board-engine validator running all 9 code checks on any `(board, dice, target_move, response_text)` and returning structured `{passed, failed_count, checks: [{id, name, passed, details, offending_tokens}]}` (and powering review-page `hover_spans`).
3. `backend/app/routers/`:
   - `matches.py`: Upload `.xg`/`.sgf`/`.mat`/`.bgf`, curated non-forced / blunder / close-decision filters, optional `gnubg -t` analysis, move-step validation endpoint.
   - `benchmarks.py`: CRUD for benchmarks, items (framing, archetype tags, binary Gold Checklists, `train`/`dev`/`test` split), built-in stratified seeders (`seed-stratified`, `seed-xg-v2`), and canonical external input export (`GET /api/benchmarks/{id}/export-inputs`).
   - `prompts.py`: Versioned immutable prompt template library (`/api/prompts/*`) with placeholder and blind-mode validation.
   - `experiments.py`: Provider settings, oMLX `/v1/models` discovery, background matrix launcher (`/run`, `/cancel`, `/resume`), and external trace import (`POST /api/experiments/import-traces`) — all auto-running deterministic code checks on every response.
   - `taxonomy.py`: Axial Coding CRUD for emergent `FailureMode` taxonomy, unclustered note viewer, assisted clustering of open-coding notes, and bulk tag assignment.
   - `reviews.py`: Blinded review sessions (deterministic per-position shuffling, `per_position` vs `strict_blind` enforcement), queue filtering/prioritization (`code_eval_failed_first`, search), binary Pass/Fail + Open Coding journal saving, inline annotations, per-position ranking, and unblinding.
   - `judges.py`: Binary LLM-as-Judge runs (`/api/judges/*`) calibrated strictly on `train`-split few-shot examples with canonical board grounding.
   - `analytics.py`: Pass-All Leaderboard (`Human Pass %`, `Blocker Pass-All %`, `Full Pass-All %`, `Code-Eval Pass %`, `Concepts Hit %`, 95% Wilson/Kish CIs, `tok/s`, cost), Failure Mode Pareto Matrix, Representation / Prompt-Mode / Prompt-Version Ablations, blind `choose_move` table, and **TPR/TNR Confusion Matrix** by `train`/`dev`/`test` split with exact disagreement traces.
   - `export.py`: Portable JSON, CSV, and Narrative Markdown Findings Report export/import (enforced locked while blind sessions are open).

## Frontend Pages (`frontend/src/pages/`)

1. `ImportPickerPage.tsx` — Upload `.xg`/`.sgf`/`.mat`/`.bgf`, seed built-in stratified benchmarks, filter non-forced / equity swings, optional `gnubg` analysis, configure framing (`single_best` / `contrast`), archetype tags, `train`/`dev`/`test` split, and binary Gold Key Concepts, and bookmark into an Eval Set.
2. `PromptsPage.tsx` — Manage immutable checkerplay prompt versions (`v1`, `v2`, …) with 5-field editor and code-enforced placeholder / blind-mode validation.
3. `ExperimentRunnerPage.tsx` — Configure local oMLX (auto-discover) + hyperscalers + Demo models × Prompt Versions × Prompt Modes × 5 Board Representations × Samples, run background matrix jobs (`Cancel` / `Resume`), or use the **External System Traces (NeonDojo → NeonJudge)** card (`Export Inputs (.json)` / `Import Traces (.json)`).
4. `ExpertReviewPage.tsx` — Minimal, keyboard-first binary trace reviewer (`P` Pass / `F` Fail / `N` Next / `E` Open-Coding Note), **`Rendered` | `Raw .md`** Markdown toggle, sticky SVG board with cross-highlighting, queue triage (`Code-Eval Failed First`, search), collapsible prompt/code-eval/thinking drawers, inline span annotations, emergent taxonomy pills, `Focus` / `Stack` / `2-Up`, and Rank & Reveal modal.
5. `AxialCodingPage.tsx` — Dedicated Error Analysis studio to inspect open-coding journals, run assisted note clustering, define/merge emergent `FailureMode` categories (`Blocker` vs `Tolerable`), and track failure counts toward theoretical saturation.
6. `AnalyticsDashboardPage.tsx` — Pass-All Leaderboard with 95% CIs & drilldown, Failure Mode Pareto Matrix, Representation / Prompt-Mode / Prompt-Version Ablations, blind `choose_move` scoring table, **TPR/TNR Evaluator Validation** & **Binary LLM-as-Judge Lab** with disagreement inspector, and Narrative Markdown / JSON / CSV exports.
