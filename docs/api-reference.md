# API & SQLite Schema Reference

The FastAPI backend exposes interactive OpenAPI docs at `http://127.0.0.1:8001/docs` when running locally.

## Core REST Endpoints

Timestamps are UTC ISO 8601 with an explicit offset (`2026-12-19T23:30:00+00:00`).

| Group | Endpoints |
| :--- | :--- |
| **Health, Meta & Demo** | `GET /api/health`, `GET /api/meta` (app version, board reps, `choose_move` guards, supported `providers`, default generation/judge/UI config from `backend/neonjudge.toml`, including `defaults.judge_run`), `POST /api/seed-demo` |
| **Matches** | `POST /api/matches/import` (returns `skipped_records`, the unreadable `.xg` records by type), `GET /api/matches`, `GET /api/matches/{id}/positions`, `POST /api/matches/positions/{id}/analyze-gnubg`, `POST /api/matches/positions/{id}/validate-move`, `GET /api/matches/gnubg-status` |
| **Benchmarks** | `GET /api/benchmarks`, `POST /api/benchmarks`, `POST /api/benchmarks/seed-stratified`, `POST /api/benchmarks/seed-xg-v2`, `GET /api/benchmarks/{id}`, `GET /api/benchmarks/{id}/export-inputs` (canonical JSON manifest for external apps like `NeonDojo`), `DELETE /api/benchmarks/{id}`, `POST /api/benchmarks/{id}/items`, `PATCH /api/benchmarks/items/{id}`, `DELETE /api/benchmarks/items/{id}` |
| **Prompt Library** | `GET /api/prompts`, `GET /api/prompts/built-in`, `POST /api/prompts`, `POST /api/prompts/{id}/versions`, `DELETE /api/prompts/{id}?all_versions=false` |
| **Experiments** | `GET /api/experiments/providers`, `POST /api/experiments/providers`, `GET /api/experiments/omlx/models`, `POST /api/experiments/run` (queues background matrix, returns immediately), `POST /api/experiments/import-traces` (import finished external traces e.g. from `NeonDojo` and score with deterministic code checks), `GET /api/experiments/runs` (status + progress + `model_label` + `prompt_label` + `source_app` + `imported`), `POST /api/experiments/runs/{id}/cancel`, `POST /api/experiments/runs/{id}/resume`, `GET /api/experiments/renders/{filename}` |
| **Blinded Reviews** | `GET /api/reviews/sessions`, `POST /api/reviews/sessions` (optional `run_ids`, see below), `GET /api/reviews/sessions/{id}`, `PATCH /api/reviews/{review_id}`, `POST /api/reviews/{review_id}/annotations` and `DELETE /api/reviews/annotations/{id}` (return the updated review), `POST /api/reviews/sessions/{id}/items/{item_id}/rank` (returns the changed `reviews`), `POST /api/reviews/sessions/{id}/items/{item_id}/reveal`, `POST /api/reviews/sessions/{id}/finalize` |
| **Axial Coding Taxonomy** | `GET /api/taxonomy/{benchmark_id}`, `POST /api/taxonomy/{benchmark_id}`, `PATCH /api/taxonomy/mode/{id}`, `DELETE /api/taxonomy/mode/{id}`, `POST /api/taxonomy/{benchmark_id}/assign`, `POST /api/taxonomy/{benchmark_id}/suggest-clusters` |
| **Binary LLM-as-Judge** | `GET /api/judges/default-prompt?failure_mode_id=`, `GET /api/judges/session/{session_id}`, `POST /api/judges/run`, `DELETE /api/judges/{judge_run_id}` |
| **Analytics & Exports** | `GET /api/analytics/session/{id}`, `GET /api/export/session/{id}/json`, `GET /api/export/session/{id}/csv`, `GET /api/export/session/{id}/narrative.md`, `POST /api/export/import-bundle` |

!!! note "Server-side blinding across endpoints"
    While any blind `ReviewSession` is open (not finalized), `GET /api/analytics/session/{id}` and `GET /api/judges/session/{id}` strip model/provider/prompt identities (including `prompt_version_ablation` and `prompt_label`), and `GET /api/export/session/{id}/*` returns `HTTP 403`. The run list (`GET /api/experiments/runs` and the run objects returned by launch, import, cancel and resume) sets `aggregates_hidden: true` and returns `run_error`, `error_count`, `first_error` and `code_eval_pass_count` as `null` for every run with a response in such a session, because they pair with the review payload's provider-error notice and code-check badge. Finalize the session via `POST /api/reviews/sessions/{id}/finalize` to unlock full leaderboards and exports.

### Creating a review session (`POST /api/reviews/sessions`)

```json
{
  "benchmark_id": 1,
  "name": "Open Coding Session",
  "blind_mode": true,
  "reveal_policy": "per_position",
  "seed": 42,
  "run_ids": [3, 4, 7]
}
```

- `reveal_policy` is `per_position` (default) or `strict_blind` (anything else returns `HTTP 422`); `seed` is optional and fixes the per-position alias shuffle.
- `run_ids` (optional) limits the session to responses from those experiment runs, so errored, cancelled or obsolete runs stay out of review. Omit it (or send `null`) to review every run of the benchmark.
- `HTTP 422` when `run_ids` is an empty list, or when none of the listed runs has a response for this benchmark (for example IDs from another benchmark). Nothing is created in either case.

## SQLite Tables (WAL Mode)

Stored at `backend/data/neonjudge.db` (or `DB_PATH` in `backend/.env`, with non-secret defaults in `backend/neonjudge.toml`) with `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA busy_timeout=5000`, and `PRAGMA foreign_keys=ON`:

1. `matches` — Imported match headers and metadata.
2. `positions` — Canonical 26-slot boards, XGID, dice, match score, cube, recorded/best moves, legal move count, and compact `candidates_json` (`steps` stored; `resulting_board` reconstructed on read).
3. `benchmarks` & `benchmark_items` — Curated Eval Sets with framing mode, `dataset_split` (`train`/`dev`/`test`), archetype tags, and binary Gold Checklists.
4. `prompt_templates` — Named, immutable checkerplay prompt versions (`name`, `version`, `notes`, and 5 validated prompt text fields).
5. `failure_modes` — Emergent Axial Coding taxonomy categories (`code`, `name`, `definition`, `severity: blocker | tolerable`).
6. `experiment_runs` & `llm_responses` — Run matrix metadata (including `effort`, `n_samples`, snapshotted prompt text or external `prompt_label` fallback, `source_app`, `imported`, and `metadata` in `params_json`), `run_error` (why a failed run stopped, secrets redacted), `sample_index`, exact rendered prompt/PNG snapshot, final prose, hidden thinking trace, deterministic `code_eval_json` (all 6 code checks), blind `move_choice_json`, `tokens_per_sec`, latency, and estimated USD cost.
7. `review_sessions`, `response_reviews` & `inline_annotations` — Blinded session config (`per_position` vs. `strict_blind`), deterministic per-position aliases, binary `verdict`, Open Coding journal, `non_model_issue` flag, assigned failure mode IDs, checked concepts, rankings, and text span annotations.
8. `llm_judge_runs` & `llm_judge_verdicts` — Persisted binary LLM-as-Judge runs (`failure_mode_id`, rubric prompt, `train`-only `few_shot_count`, target splits) and per-review verdicts, reasoning, latency, and cost.

## External Trace Contract (`NeonDojo` → `NeonJudge`)

For the full end-to-end CLI and UI workflow (including `NeonDojo`'s `neonjudge_eval` runner and example JSON payloads), see [ML Engineer Guide — Evaluating External Production Systems](ml-engineer-guide.md#6-evaluating-external-production-systems-neondojo--neonjudge).

### `GET /api/benchmarks/{id}/export-inputs`

Exports a canonical benchmark manifest (`schema_version: "1.0"`) with `benchmark_id`, `benchmark_name`, `description`, `item_count`, and `items[]`. Each item provides:

- `benchmark_item_id`, `dataset_split`, `framing_mode`, `xgid`, `dice` (`[d1, d2]`)
- `match_length`, `away_player`, `away_opp`, `crawford`, `cube_value`, `cube_owner`
- `target_move`, `contrast_move`, `recorded_move`, `best_move`, `equity_loss`
- `archetype_tags`, `gold_checklist`
- `board` (canonical 26-slot player-on-roll orientation: index `0` opponent bar `<= 0`, `1..24` points `> 0` player moving `24 → 1` and `< 0` opponent moving `1 → 24`, index `25` player bar `>= 0`) and `candidates[]`

### `POST /api/experiments/import-traces`

Ingests finished external traces as a native `ExperimentRun` (tagged `imported: true` with an `imported` badge in `2. Experiment Runner`), runs all 6 deterministic code checks + `<think>` extraction + blind `choose_move` scoring, and stores them for blinded Open → Axial Coding and analytics:

- Top-level fields: `benchmark_id`, `source_app` (default `"neondojo"`), `model_provider` (optional, defaults to `source_app`), `model_id`, `effort` (`low` | `medium` | `high` | `xhigh` | `max` | `null`), `prompt_label` (stored in `params_json` as fallback when no prompt template snapshot exists), `prompt_mode` (default `"engine_grounded"`), `board_rep` (default `"external_custom"`), `framing_mode` (default `"item_default"`), `metadata` (free-form dict), and `traces[]`.
- Per-trace fields: `benchmark_item_id` or `xgid` (auto-canonicalizes `turn=-1` XGIDs), `sample_index` (0-based), `rendered_prompt_text`, `response_text`, `thinking_trace`, `latency_ms`, `tokens_per_sec`, `input_tokens`, `output_tokens`, `thinking_tokens`, `cost_usd`, and `error_message`. Unmatched items, duplicates, or `choose_move` isolation violations return `HTTP 422`.
