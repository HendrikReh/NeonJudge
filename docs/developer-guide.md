# Developer Guide

This guide covers NeonJudge's architecture, domain contracts, non-negotiable evaluation invariants, and local development workflow for contributors and maintainers.

## 1. Architecture & Repository Map

NeonJudge is a local-first web application with a **Python 3.11+ FastAPI + SQLite (WAL)** backend and a **React 19 + TypeScript + Vite 6 + Tailwind CSS v4** frontend. It runs cleanly on macOS Apple Silicon (with local oMLX and optional `gnubg -t`) and on Linux CI (`ubuntu-latest`) with zero native binary dependencies.

```text
NeonJudge/
├── assets/                     # Canonical SVGs & PNGs (logo, banner, social preview)
├── backend/
│   ├── pyproject.toml          # Dependencies & flat-layout setuptools include=["app*"]
│   ├── neonjudge.toml          # Non-secret defaults (ports, CORS, timeouts, concurrency, pricing, UI)
│   ├── app/
│   │   ├── main.py             # FastAPI app, restricted CORS, lifespan (init_db + mark_interrupted_runs), /api/meta, routers
│   │   ├── config.py           # Pydantic Settings (neonjudge.toml + backend/.env overrides, API keys, gnubg)
│   │   ├── blinding.py         # Shared open-session blinding guard for Analytics, Judges, Exports & the run list
│   │   ├── db/                 # SQLAlchemy WAL engine, ORM models, queries.py eager-loading, migrations, schemas
│   │   ├── engine/             # 26-slot BoardState, XGID codec, legal moves, compact analysis, PNG renderer, gnubg CLI
│   │   ├── evals/              # code_checks.py (9 checks), move_choice.py, metrics.py (Wilson/Kish + TPR/TNR), llm_judge.py
│   │   ├── parsers/            # .xg (RGMH/SaveRecord), .sgf, .mat, .bgf + registry
│   │   ├── prompts/            # 5 board representations, PromptText validation, template builder, judge/*.md rubrics
│   │   ├── runners/            # Pooled http.py, oMLX, Anthropic/Gemini, Mock, provider registry, background orchestrator
│   │   └── routers/            # matches, benchmarks, prompts, experiments, taxonomy, reviews, judges, analytics, export
│   └── tests/                  # conftest.py (temp DB isolation) + pytest unit & API tests
├── frontend/
│   ├── public/                 # Mirrored favicon.svg & neonjudge-logo.svg
│   └── src/
│       ├── api/client.ts       # Typed fetch client for /api/*
│       ├── types/index.ts      # Shared API & domain TypeScript interfaces
│       ├── components/ui/      # Shared Tailwind primitives (Card, Button, Modal, useConfirm) + toast.tsx (useNotify)
│       ├── components/shell/   # App header, eval set / session bar, Help dialog
│       ├── components/positions/ # Sample sets dialog, add-to-eval-set form
│       ├── components/board/   # BackgammonBoardSVG.tsx, boardGeometry.ts, moveTokenParser.ts + Vitest
│       ├── components/review/  # MarkdownResponse.tsx, markdownParser.ts (Rendered | Raw .md) + Vitest, ResponseCard, BoardPanel
│       ├── components/analytics/ # Sections of the Results page + shared stats.tsx (StatTile, AblationPanel, DisagreementList)
│       ├── components/runner/  # Sections of the Experiments page (providers, matrix, cost estimate, sessions, runs table)
│       ├── components/taxonomy/ # Failure mode create / edit form
│       ├── route.ts            # Hash routes: page, eval set, session, position, results view
│       └── pages/              # Positions (ImportPicker), Prompts, Experiments, Review, Failure modes (AxialCoding), Results (Analytics)
├── docs/                       # Zensical GitHub Pages handbook sources
├── docs-theme/                 # Shared Neon handbook cover & layout theme
├── zensical.toml               # Strict docs site configuration
└── sample_data/                # 9 real 13pt .xg matches, stratified v1 & XG v2 JSONs, demo .mat
```

---

## 2. Six Non-Negotiable Invariants

Never regress these architectural contracts (enforced by tests and documented in the repo's `AGENTS.md`):

1. **Binary Pass/Fail Only:** Human verdicts are strictly `'pass' | 'fail' | None`, with binary Gold Key Concepts and grouped **Blocker Pass-All %** / **Full Pass-All %** (with 95% Wilson/Kish CIs). Never introduce 1–5 Likert averages.
2. **Error Analysis First (Open → Axial Coding):** Preserve free-text `open_coding_note`, `non_model_issue`, inline span annotations, and emergent `FailureMode` CRUD + clustering.
3. **Deterministic Code Checks First:** Every generated or externally imported (`POST /api/experiments/import-traces`) `LLMResponse` passes through `run_code_checks` (`backend/app/evals/code_checks.py`: `CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`) before saving. Keep checks fast, deterministic, and zero-cost.
4. **Server-Side Blinding Across All Endpoints:** Strip model/provider/effort/prompt/board/speed/cost/rendered-prompt/thinking-trace/image-URL fields on unrevealed reviews; enforce `HTTP 403` on per-position reveal under `strict_blind`; serve Analytics & Judge endpoints model-free (including stripping `prompt_version_ablation` and `prompt_label`) and return `HTTP 403` on exports while any blind session is open. The experiment run list nulls the review-pairable per-run aggregates (`error_count`, `first_error`, `code_eval_pass_count`; `blind_run_aggregates` in `backend/app/blinding.py`) for runs under open blind review.
5. **Prompt-Mode & `choose_move` Isolation:** `position_only` must never include equities, diffs, or win/gammon/BG percentages. `choose_move` is launch-only, `position_only`-only, excludes `before_after_diff`, renders `vision_png` without arrows, and forbids `{target_move}` / `{contrast_move}` placeholders in `task_choose` (enforced in `validate_prompt_text` and `validate_launch`).
6. **Leak-Free Splits & Evaluator Validation:** Preserve `train` / `dev` / `test` splits; `select_train_few_shot_examples` must draw strictly from `train`; compute confusion-matrix **TPR** and **TNR** with `Positive = Error / Fail` via the shared `backend/app/evals/metrics.py` helper.

---

## 3. Core Engineering Contracts

### Canonical Board Orientation & XGID Parity

`BoardState.points` (`backend/app/engine/board.py`) is always a 26-slot integer list from the **player-on-roll's perspective**:

- Index `0`: opponent bar (`<= 0`)
- Indices `1..24`: board points (`> 0` player moving `24 → 1`; `< 0` opponent moving `1 → 24`)
- Index `25`: player bar (`>= 0`)

All parsers (`xg`, `sgf`, `mat`, `bgf`) normalize into this orientation with `turn = 1` in XGID. Never break XGID round-trip parity (`test_board_and_moves.py`).

### Single Source of Truth for Move-Token Legality

`classify_move_tokens` (`backend/app/evals/code_checks.py`) powers **both** deterministic code checks (`CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`) and review-page hover chips (`move_spans` attached to each review item).

- **Do not** re-add move legality rules to `frontend/src/components/board/moveTokenParser.ts` — it only renders backend `move_spans` and client-side point references (`5-point`, `bar point`, `midpoint`).
- `frontend/src/components/review/MarkdownResponse.tsx` and `markdownParser.ts` (**Rendered | Raw `.md`** toggle) slice backend `move_spans` by character offset (`sliceMoveSpans`) so formatted Markdown headings, lists, bold/italic, inline code, and tables preserve exact server-validated hover chips.
- Whenever you change `classify_move_tokens`, regenerate the shared Vitest contract fixture:

```bash
cd backend && UPDATE_FIXTURES=1 .venv/bin/pytest tests/test_move_spans.py
```

### Compact Candidate Storage

`positions.candidates_json` stores `steps` rather than embedding a full 26-slot `resulting_board` dict per candidate. On read, `resulting_board` is reconstructed deterministically from `board` + `steps` (`backend/app/engine/analysis.py`). `compact_stored_candidates(engine)` runs idempotently on startup to migrate legacy databases.

### Background Job Orchestrator & Per-Provider Concurrency

`POST /api/experiments/run` (`backend/app/runners/orchestrator.py`) validates the launch matrix, creates `queued` `ExperimentRun` rows, schedules execution via FastAPI background tasks, and returns immediately:

- **Per-provider semaphores & pooled HTTP:** `runner.concurrency` in `backend/neonjudge.toml` defaults to `1` concurrent call for `omlx` (prevents Apple Silicon KV-cache contention), `4` for `mock`, and `3` for cloud providers. Both experiment runners and concurrent LLM-as-Judge runs share a pooled `httpx.AsyncClient` (`backend/app/runners/http.py`, closed cleanly on FastAPI shutdown).
- **Retries:** Up to `runner.max_attempts` (`3`) attempts with exponential backoff (`runner.backoff_s`) on transient HTTP 429 / 5xx / timeout / connection errors.
- **Persistence & recovery:** Each trace commits independently so SQLite write locks are never held across HTTP calls. LLM-as-Judge runs (`execute_llm_judge_run` in `backend/app/evals/llm_judge.py`) likewise write nothing until all judge calls have returned, then store the run and its verdicts in one short transaction. Shared eager-loading helpers live in `backend/app/db/queries.py`. On server restart, `lifespan` runs `mark_interrupted_runs(db)` so queued/running runs become `interrupted` and resumable via `POST /api/experiments/runs/{id}/resume`.
- **Prompt snapshots & externalized judge rubrics:** Runs store the exact `PromptText` used in `params_json`, decoupling historical runs from prompt deletions. Default LLM-as-Judge rubric prompts live in `backend/app/prompts/judge/{overall,failure_mode}.md`.

### Secret Redaction, Restricted CORS & `.env` Hygiene

- Never commit `backend/.env`, API keys, or `backend/data/*.db`. Put non-secret defaults in `backend/neonjudge.toml` (override any nested key via `__`, e.g., `RUNNER__MAX_ATTEMPTS=5`, or in `backend/.env`).
- `CORSMiddleware` restricts origins to `cors_origins` from `backend/neonjudge.toml` (`http://127.0.0.1:5173`, `http://localhost:5173`) with `allow_credentials=False`. CORS only hides responses, so `refuse_cross_site_requests` in `backend/app/main.py` also refuses browser requests from other sites (`Sec-Fetch-Site: cross-site`/`same-site`, or an `Origin` outside `cors_origins`) with `HTTP 403` before a route runs. Requests from configured origins, through the Vite proxy (`same-origin`) and from non-browser clients (no `Origin`, e.g. `curl` or trace imports) pass. Frontend configuration constants (board reps, `choose_move` guards, default params, poll interval) are served from `GET /api/meta`.
- Pass provider keys in request headers (e.g., `x-goog-api-key` for Gemini, never query params) and wrap persisted error strings through `redact_secrets()` (`backend/app/runners/base.py`). `GET /api/experiments/omlx/models` sends the stored oMLX key only to the configured `omlx_base_url`; any other `base_url` is queried without a key.

### Database Schema Evolution

SQLAlchemy's `create_all()` creates new tables (like `prompt_templates`, `llm_judge_runs`, `llm_judge_verdicts`) automatically, but never alters existing tables. When adding a column to an existing table, register it in `_ADDED_COLUMNS` in `backend/app/db/database.py` so `add_missing_columns(engine)` migrates existing SQLite databases idempotently on startup.

---

## 4. Local Dev Workflow & Conventions

### Configurable Ports & Environment

Configure overrides in gitignored `backend/.env` (`backend/app/config.py` defaults `OMLX_BASE_URL` to `http://127.0.0.1:8080/v1` and `OMLX_API_KEY` to `"omlx-local"`; set `http://127.0.0.1:8000/v1` for the local Apple Silicon oMLX+Splash+DFlash2+Qwen4 server):

```dotenv
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8001
OMLX_BASE_URL=http://127.0.0.1:8000/v1
OMLX_API_KEY=omlx-local
ANTHROPIC_API_KEY=sk-ant-...
```

Frontend Vite overrides: `VITE_PORT=5173`, `VITE_BACKEND_PORT=8001` (or `VITE_API_TARGET=http://127.0.0.1:8001`).

### Branding Assets Pipeline

`assets/` is the canonical source of truth for brand SVGs/PNGs. After modifying `assets/neonjudge-*.svg` or `assets/github-social-preview.svg`, re-rasterize PNGs with `rsvg-convert` and mirror them into `docs/assets/` and `frontend/public/`.

### Pre-PR Verification Checklist

Run all three checks before opening a PR (see [Tester & QA Guide](testing-guide.md) for details):

```bash
# 1. Backend lint & tests (isolated temp DB)
cd backend && .venv/bin/ruff check . && .venv/bin/pytest -v tests

# 2. Frontend lint, typecheck, Vitest & production build
cd frontend && npm run lint && npm run typecheck && npm test && npm run build

# 3. Strict Zensical docs build
zensical build --clean --strict && test -s site/index.html
```

### Task Tracking with Beads (`bd`)

This repository tracks issues and durable project memories with **Beads (`bd`)**:

```bash
bd ready                # Find unblocked open work
bd show <id>            # Inspect issue details
bd update <id> --claim  # Claim work before editing
bd close <id> --reason="..."
bd memories             # Inspect durable project facts
```
