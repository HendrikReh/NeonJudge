# API & SQLite Schema Reference

The FastAPI backend exposes interactive OpenAPI docs at `/docs` when running locally.

## Core REST Endpoints

| Group | Endpoints |
| :--- | :--- |
| **Health & Demo** | `GET /api/health`, `POST /api/seed-demo` |
| **Matches** | `POST /api/matches/import`, `GET /api/matches`, `GET /api/matches/{id}/positions`, `POST /api/matches/positions/{id}/analyze-gnubg`, `POST /api/matches/positions/{id}/validate-move`, `GET /api/matches/gnubg-status` |
| **Benchmarks** | `GET /api/benchmarks`, `POST /api/benchmarks`, `GET /api/benchmarks/{id}`, `POST /api/benchmarks/{id}/items`, `PATCH /api/benchmarks/items/{id}`, `DELETE /api/benchmarks/items/{id}` |
| **Experiments** | `GET /api/experiments/providers`, `POST /api/experiments/providers`, `GET /api/experiments/omlx/models`, `POST /api/experiments/run` (queues runs, returns at once), `GET /api/experiments/runs` (status + progress), `POST /api/experiments/runs/{id}/cancel`, `POST /api/experiments/runs/{id}/resume`, `GET /api/experiments/renders/{filename}` |
| **Blinded Reviews** | `GET /api/reviews/sessions`, `POST /api/reviews/sessions`, `GET /api/reviews/sessions/{id}`, `PATCH /api/reviews/{review_id}`, `POST /api/reviews/{review_id}/annotations`, `DELETE /api/reviews/annotations/{id}`, `POST /api/reviews/sessions/{id}/items/{item_id}/rank`, `POST /api/reviews/sessions/{id}/items/{item_id}/reveal`, `POST /api/reviews/sessions/{id}/finalize` |
| **Axial Coding Taxonomy** | `GET /api/taxonomy/{benchmark_id}`, `POST /api/taxonomy/{benchmark_id}`, `PATCH /api/taxonomy/mode/{id}`, `DELETE /api/taxonomy/mode/{id}`, `POST /api/taxonomy/{benchmark_id}/assign`, `POST /api/taxonomy/{benchmark_id}/suggest-clusters` |
| **Analytics & Exports** | `GET /api/analytics/session/{id}`, `GET /api/export/session/{id}/json`, `GET /api/export/session/{id}/csv`, `GET /api/export/session/{id}/narrative.md`, `POST /api/export/import-bundle` |

## SQLite Tables (WAL Mode)

Stored at `backend/data/neonjudge.db` with `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`:

1. `matches` — Imported match headers and metadata.
2. `positions` — Canonical 26-slot boards, XGID, dice, match score, cube, recorded/best moves, legal move count, and candidate lists.
3. `benchmarks` & `benchmark_items` — Curated Eval Sets with framing mode, `dataset_split` (`train`/`dev`/`test`), archetype tags, and binary Gold Checklists.
4. `failure_modes` — Emergent Axial Coding taxonomy categories (`code`, `name`, `definition`, `severity: blocker | tolerable`).
5. `experiment_runs` & `llm_responses` — Run matrix metadata, exact rendered prompt/PNG snapshot, final prose, hidden thinking trace, deterministic `code_eval_json`, `tokens_per_sec`, latency, and estimated USD cost.
6. `review_sessions`, `response_reviews` & `inline_annotations` — Blinded session config (`per_position` vs. `strict_blind`), deterministic per-position aliases, binary `verdict`, Open Coding journal, `non_model_issue` flag, assigned failure mode IDs, checked concepts, rankings, and text span annotations.
