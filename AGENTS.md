# NeonJudge (`NeonJudge`)

Local-first backgammon LLM checkerplay evaluation and expert review studio. Built with a Python 3.11+ **FastAPI + SQLite (WAL)** backend (`backend/`) and a **React 19 + TypeScript + Vite 6 + Tailwind CSS v4** frontend (`frontend/`). Licensed under MIT.

Part of the **Apple Silicon Backgammon Suite** alongside `HendrikReh/neondojo`, `HendrikReh/neongammon`, and `HendrikReh/puretd`.

---

## 1. Platform Scope & Core Architectural Invariants

- **Local-first on Apple Silicon (oMLX + hyperscalers):** Designed to run locally right alongside **oMLX** (`backend/neonjudge.toml` & `backend/app/config.py` default `OMLX_BASE_URL` to `http://127.0.0.1:8080/v1`, configurable via `backend/neonjudge.toml`, `backend/.env`, or the Experiments page — e.g., `http://127.0.0.1:8000/v1` for the Apple Silicon oMLX+Splash+DFlash2+Qwen4 setup, while NeonJudge's FastAPI backend defaults to `:8001` to avoid port collisions) and optional local `gnubg -t` on macOS, while remaining pure Python + TypeScript so CI tests and Zensical docs build cleanly on Linux `ubuntu-latest`.
- **Provider Focus & OpenAI Budget:** Evaluate, tune and recommend local oMLX models and OpenAI models first; bring in other generation providers when the user asks. Scoring stays with the calibrated Binary LLM-as-Judge. OpenAI usage draws on the user's fixed monthly budget: estimate the cost of every paid run up front (rates in `[pricing.models]` of `backend/neonjudge.toml`), and get the user's approval before batch jobs such as Benchmark sweeps or LoRA teacher-trace generation. Check current per-model results in [the Session #6 case study](docs/case-study-session6.md) before choosing a model.
- **Optional Local Backgammon Engines:** When running local evaluation workflows or parser/ground-truth verification on macOS, agents may detect and utilize locally installed backgammon engines if present (**GNU Backgammon** `gnubg -t`, **BGBlitz**, **eXtremeGammon**) without hardcoding workstation-specific paths. Unit tests, CI (`ubuntu-latest`), and docs builds MUST remain completely independent of local engine binaries.
- **Hamel Husain & Shreya Shankar Evals FAQ Invariants (Do Not Regress):**
  1. **Binary Pass/Fail over 1–5 Likert Scales:** Keep human trace verdicts strictly binary (`pass` | `fail` | `null`), binary Gold Key Concept sub-checks, and grouped **Blocker Pass-All %** / **Full Pass-All %** metrics (with Wilson/Kish 95% CIs). Never reintroduce weighted 1–5 Likert composite scores.
  2. **Error Analysis First (Open Coding → Axial Coding):** Do not force rigid upfront rubrics before inspecting traces. Preserve the free-text `open_coding_note` journal, `non_model_issue` flag, inline span annotations, and emergent [`FailureMode`](backend/app/db/models.py) taxonomy CRUD + clustering workflow.
  3. **Deterministic Code-Based Evaluators First:** Every generated or externally imported (`POST /api/experiments/import-traces`) `LLMResponse` MUST pass through [`run_code_checks`](backend/app/evals/code_checks.py) (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`) before saving. Keep code checks fast, deterministic, and zero-cost.
  4. **Server-Side Blinding Integrity:** In [`backend/app/routers/reviews.py`](backend/app/routers/reviews.py) and [`backend/app/blinding.py`](backend/app/blinding.py), NEVER leak `model_id`, `model_provider`, `effort`, `prompt_label`, `prompt_mode`, `board_rep`, `tokens_per_sec`, `cost_usd`, `rendered_prompt_text`, `rendered_image_url`, or `thinking_trace` on unrevealed items. Enforce `strict_blind` locks server-side (`HTTP 403` on per-position reveal until finalized), strip identities (including `prompt_version_ablation` and `prompt_label`) from Analytics & Judge endpoints while any blind session is open, and return `HTTP 403` on exports until finalized.
  5. **Prompt Mode Isolation:** In [`backend/app/prompts/templates.py`](backend/app/prompts/templates.py), `position_only` MUST NEVER include engine equities, diffs, or win/gammon/BG percentages. Blind move selection (`choose_move` framing) MUST NEVER show the target, contrast, or candidate moves: it is launch-only (and enforced on `POST /api/experiments/import-traces`), `position_only` only, and excludes `before_after_diff` (validated in [`validate_launch`](backend/app/runners/orchestrator.py)).
  6. **Evaluator Validation (TPR / TNR) & Dataset Splits:** Preserve `train` / `dev` / `test` splits on `BenchmarkItem`, strictly `train`-only few-shot selection in [`backend/app/evals/llm_judge.py`](backend/app/evals/llm_judge.py), and confusion-matrix **TPR** (recall on failures) / **TNR** (specificity on passes) calculations in [`backend/app/evals/metrics.py`](backend/app/evals/metrics.py) / [`backend/app/routers/analytics.py`](backend/app/routers/analytics.py) (where Positive = Error/Fail).

---

## 2. Repository Map

```text
NeonJudge/
├── assets/                     # Canonical NeonJudge brand SVGs & PNGs (logo, banner, social preview, favicon)
├── backend/
│   ├── pyproject.toml          # Dependencies & setuptools find include=["app*"]
│   ├── neonjudge.toml          # Non-secret defaults (ports, CORS, timeouts, concurrency, pricing, UI)
│   ├── app/
│   │   ├── main.py             # FastAPI app, restricted CORS, routers, /api/health, /api/meta, /api/seed-demo
│   │   ├── config.py           # Pydantic Settings (neonjudge.toml + backend/.env overrides, API keys, gnubg bin)
│   │   ├── blinding.py         # Shared open-session blinding guard for Analytics, Judges & Exports
│   │   ├── db/                 # SQLAlchemy WAL engine, ORM models, queries.py eager-loading, migrations, schemas
│   │   ├── engine/             # 26-slot BoardState, XGID codec, legal moves, PNG renderer, gnubg CLI
│   │   ├── evals/              # code_checks.py (9 checks), move_choice.py, metrics.py, llm_judge.py
│   │   ├── parsers/            # .xg (RGMH/zlib), .sgf, .mat, .bgf parsers + registry
│   │   ├── prompts/            # 5 board representations, versioned templates, judge/*.md rubric prompts
│   │   ├── runners/            # Pooled http.py, oMLX, Anthropic, Gemini, OpenAI-compat, Mock, Orchestrator
│   │   └── routers/            # matches, benchmarks, prompts, experiments, taxonomy, reviews, judges, analytics, export
│   └── tests/                  # conftest.py (temp DB isolation) + pytest unit & API workflow tests
├── frontend/
│   ├── public/                 # favicon.svg & neonjudge-logo.svg
│   └── src/
│       ├── api/client.ts       # Typed fetch client for /api/*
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
├── docs/                       # Zensical GitHub Pages handbook sources + assets
├── docs-theme/                 # Zensical custom cover & shared Neon manual theme (main.html, landing.html)
├── zensical.toml               # GitHub Pages site configuration
├── requirements-docs.txt       # Pinned zensical version
└── sample_data/                # 9 real 13pt .xg matches, stratified v1 & XG v2 JSONs, demo .mat
```

---

## 3. Build, Test & Verification Commands

Run all three checks before committing or merging to `main`:

### Backend Tests (`pytest`)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest -v tests
```

### Frontend Typecheck & Production Build
```bash
cd frontend
npm install
npm run lint
npm run typecheck
npm test
npm run build
```

### GitHub Pages Handbook (Strict Validation)
```bash
python3 -m pip install -r requirements-docs.txt
zensical build --clean --strict
test -s site/index.html
```

---

## 4. Domain & Engineering Conventions

- **Canonical Board Orientation:** `BoardState.points` is always a 26-slot integer list from the **player-on-roll's perspective**: index `0` = opponent bar (`<= 0`), indices `1..24` = points (`> 0` player moving `24 → 1`, `< 0` opponent moving `1 → 24`), index `25` = player bar (`>= 0`). Never break XGID round-trip parity (`test_board_and_moves.py`).
- **Cross-Highlighting & Markdown Consistency:** Move-token legality has one source of truth: [`classify_move_tokens`](backend/app/evals/code_checks.py) feeds both the deterministic code checks and the review page's hover verdicts (`move_spans` on each review item, via `hover_spans`). Never re-add legality rules to [`frontend/src/components/board/moveTokenParser.ts`](frontend/src/components/board/moveTokenParser.ts); it only renders backend spans and client-side point references (`5-point`, `bar point`, `midpoint`). [`MarkdownResponse.tsx`](frontend/src/components/review/MarkdownResponse.tsx) and [`markdownParser.ts`](frontend/src/components/review/markdownParser.ts) (`Rendered | Raw .md` toggle) slice backend `move_spans` by character offset so formatted Markdown preserves exact hover chips. After changing the classifier, regenerate the shared Vitest fixture with `UPDATE_FIXTURES=1 pytest tests/test_move_spans.py`.
- **Single-Source-of-Truth Suite Boundary (`NeonDojo` ↔ `NeonJudge`):** `NeonDojo` owns production AI assessment prompts and deterministic position-facts generation (`position_facts.rs`, `BASE_SYSTEM_PROMPT`); `NeonJudge` owns canonical benchmarks (`GET /api/benchmarks/{id}/export-inputs`, `schema_version: "1.0"`), external trace ingestion (`POST /api/experiments/import-traces`, with `prompt_label` fallback and `imported` badge), 9 deterministic code checks, blinded Open → Axial Coding, Pass-All analytics, and Binary LLM-as-Judge. Do not duplicate `NeonDojo`'s production prompt builder inside `NeonJudge`.
- **Setuptools Flat Layout:** Keep `[tool.setuptools.packages.find] include = ["app*"]` in [`backend/pyproject.toml`](backend/pyproject.toml) so runtime `backend/data/` directories never break editable installs.
- **Branding Assets:** Keep `assets/` as the canonical source of truth for SVGs/PNGs. When modifying `assets/neonjudge-*.svg` or `assets/github-social-preview.svg`, re-rasterize PNGs with `rsvg-convert` and mirror them into `docs/assets/` and `frontend/public/`.
- **Secrets Hygiene:** Never commit `.env`, API keys, or SQLite `.db` files containing private traces. Local provider keys live only in runtime settings or gitignored `.env`.

---

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:cdcea925 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready                # Find available work
bd show <id>            # View issue details
bd update <id> --claim  # Claim work
bd close <id>           # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for durable project facts — not per-tool memory files, which fragment across accounts; keep per-operator preferences in your harness's own memory

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

