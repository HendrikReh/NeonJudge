# Changelog

All notable changes to **NeonJudge** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- **LoRA Training Config (`NeonJudge-3t7.16`):** The generated MLX config corrects oversized early updates (Adam bias correction, warmup, cosine decay) and saves a checkpoint every 20 iterations instead of 100. In a short Gemma 4 31B run, corrected updates delayed the pilot's collapse into unreadable text but did not prevent it, so check a few free answers from early checkpoints.

### Documentation
- **Stop, Restart and Update (`NeonJudge-qcm`):** The user guide now explains how to stop, restart and update NeonJudge and what stopping the backend affects. The README and handbook link to it, and all of them give `http://localhost:5173` as the frontend address, because `127.0.0.1` does not open on some Macs.

## [0.4.1] - 2026-12-22

Two fixes: code checks no longer fail three kinds of correct text, and Review drops its grading hint once there is nothing left to grade.

> **Comparing with v0.4.0 results:** Stored responses keep the checks they were saved with. Code-check and Full Pass-All rates of new runs can be slightly higher because these false alarms are gone.

### Upgrade Notes
- Run `pip install -e ".[dev]"` in `backend/` again and restart the backend, so that it uses the corrected checks and reports version 0.4.1. There are no database or setting changes.

### Fixed
- **False Alarms in Code Checks (`NeonJudge-dxw`):** Three kinds of correct text failed `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER` or `CODE_PIP_MATH_OK`: moves in hyphen notation ("12-10/13-11" was read as 10/13), the distance of a single checker ("a man on the 24-point has to travel 24 pips"), and plans for later numbers ("your next 6s: 8/2"). Distances are compared with the checker on the named point, so wrong ones still fail. Re-scoring 847 stored responses clears 3 of 194 failures, all of them false alarms, and adds none. Stored verdicts are unchanged.
- **Leftover Grading Hint in Review (`NeonJudge-yqh`):** "Grade them all to see patterns" stayed in sessions with fewer than 30 responses after everything was graded. The hint now disappears once everything is graded or the session is finalized.

## [0.4.0] - 2026-12-22

Reworked interface, three new deterministic code checks, OpenAI reasoning-model support, an MLX LoRA distillation pipeline, and fixes from a full codebase review, including the oMLX key leak and blind-review leaks.

> **Comparing with v0.3.0 results:** Code checks and the LLM-as-Judge prompt changed. Stored responses keep the checks they were saved with, so Pass-All and judge rates of older runs are not directly comparable with new ones. Repeat the runs, and the judge runs, you want to compare.

### Upgrade Notes
- Unknown values for closed settings such as `reveal_policy`, `dataset_split` or `severity` now return `HTTP 422` (`NeonJudge-azw.8`).
- Requests from other web origins are refused with `HTTP 403`; add your frontend's origin to `cors_origins` if it is not served from a default one (`#38`).
- Scripts that import names from the `app.db`, `app.engine`, `app.evals`, `app.prompts` or `app.runners` packages must import from their modules (`NeonJudge-azw.31`).
- Run `npm install` and `pip install -e ".[dev]"` again after updating.

### Added
- **Bar Entry, Hit and Dance Checks (`#65`):** `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK` and `CODE_DANCE_ROLLS_OK` compare explicit counts for the opponent's next roll with the legal replies. They run on generated and imported responses and in the LoRA training filter, which brings the total to 9 checks. Claims that cannot be assessed are named in the check details.
- **OpenAI GPT-5, GPT-6 and o-Series Models (`#57`):** These models now get the request they accept: `max_completion_tokens` instead of `max_tokens`, no `temperature`, and `reasoning_effort` when set. LLM-as-Judge runs accept `effort` too.
- **MLX LoRA Distillation Pipeline (`NeonJudge-3t7`, `#58`):** `backend/scripts/lora_distill.py` extracts training positions from `.xg` matches, filters teacher responses and writes `mlx-lm` training files. An offline audit excludes complete holdout matches, and every example is checked against the token limit before anything is written.
- **Choose Runs for a Review Session (`#35`, `#43`):** `POST /api/reviews/sessions` accepts `run_ids` to review only those runs' responses, documented in the API reference and review guide. On **Experiments**, tick the runs to review before starting a session. Failed session creation now shows its error instead of doing nothing.
- **Reason for Failed Runs (`NeonJudge-azw.12`):** A run that stopped on an internal error only said `failed`. The error is now logged and shown in the Experiment Runs table with API keys redacted. It is hidden while a blind session covers the run, and cleared on resume.
- **Linters in CI (`NeonJudge-azw.27`):** `ruff check` for the backend and ESLint with the React hook rules for the frontend run in CI.

### Changed & Improved
- **Reworked Interface (`NeonJudge-2yp`):** All six pages have a new layout, plainer names and one shared style:
  - **Workflow navigation:** The pages are now **Positions**, **Prompts**, **Experiments**, **Review**, **Failure modes** and **Results**, numbered in working order. Eval set, session and position are kept in the address, so a reload, a bookmark or the back button returns to the same place. **Help** explains the workflow, shortcuts and terms, and holds **Load demo workspace**.
  - **Review:** Opens on the first position that still needs a grade. A position strip shows progress, failed code checks are listed above the response, and Pass / Fail stay in view. New keys: `U` (next ungraded), `J` / `K` (next / previous position), `?` (help). Shortcuts no longer act behind an open dialog.
  - **Experiments:** The run form comes first and shows the number of responses and an estimated cost from earlier runs. Runs on paid APIs ask for confirmation. Runs are ticked in the **Runs** table to start a review session; none are ticked by default (**Tick all completed** selects them).
  - **Failure modes:** Can be edited, filtered and searched, and follow the selected session's eval set.
  - **Results:** Split into four views. Rates without graded responses show "—" instead of 0%, and confidence intervals are drawn next to the numbers.
  - **Safety and errors:** Deleting, revealing and finalizing ask first, unsaved prompt edits are protected, and load errors are shown instead of ignored.
- **Faster Axial Coding and Match Lists (`NeonJudge-azw.16`, `.17`):** Axial Coding runs a fixed handful of queries instead of several per review, and the match position list filters in SQL and leaves out boards it does not show (about half the payload).
- **No Full Reload After Annotating or Ranking (`NeonJudge-azw.15`):** Annotation and ranking endpoints return the updated reviews, and leaving an unchanged journal note no longer saves it.
- **Judge Defaults and Provider List From the Backend (`NeonJudge-azw.23`):** The Analytics and Runner pages read them from `GET /api/meta` instead of repeating them.
- **Shared Code and Typed API (`NeonJudge-azw.19`, `.20`, `.21`, `.24`):** One implementation each for scoring a response, building database rows and canonical XGIDs, and typed analytics, judge and taxonomy responses in the frontend.
- **Smaller Pages (`NeonJudge-azw.25`, `.26`):** The Analytics and Experiment Runner pages are split into section components, and unused code and the unused `lucide-react` package are gone. A failed oMLX discovery or provider save now shows its error.
- **Counts in SQL (`NeonJudge-azw.29`):** The match, benchmark and session lists no longer load every row to count it, and creating a review session reads only response ids.
- **Leaner Packages and Docs (`NeonJudge-azw.31`, `.32`):** `app.db`, `app.engine`, `app.evals`, `app.prompts` and `app.runners` no longer re-export names; import from their modules. The finished implementation plan and hardcoded test counts are removed from the handbook.
- **Current Model Prices (`#54`):** Added GPT-6, GPT-5.4 mini, Gemini 3.1, 3.8 and 4, and Claude Opus 5.6 prices, checked on 2026-12-22. Gemini thinking tokens are now billed at the output rate. Stored costs are unchanged.
- **Higher Judge Token Limit (`#37`):** The default `max_tokens` for judge calls rises from 1,024 to 4,096.

### Fixed
- **Judge Misreading the Cube and Match Score (`#53`):** The judge prompt now states what a single game, gammon and backgammon are worth to each side, and when a gammon is impossible, instead of only the cube value.
- **Unplayable Steps in `MOVE:` Lines (`#40`):** In blind move selection, steps that could not be played were skipped, so `MOVE: 8/5 6/5 4/3` on a 3-1 scored as the best play. Any unplayable or unreadable step now makes the choice illegal.
- **Correct Explanations Failing Code Checks (`#34`, `#37`):** Escaped hit markers (`6/2\*`), `6/6` home-board fractions, point pairs such as "12/11 checkers", moves described as blocked, rolls such as "5-2 plays 4/off", and pips lost to a hit no longer count as errors.
- **Half-Written Board Images (`NeonJudge-azw.6`):** Parallel calls could read a vision PNG while it was still being written. Images now appear only when complete.
- **Duplicate Failure-Mode Suggestions (`NeonJudge-azw.10`):** Cluster suggestions used other codes than the seeded taxonomy for the same error. They now point at the benchmark's existing mode; shot-counting errors became their own suggestion, `SHOT_MATH`. Stored codes are unchanged.
- **Wrong Crawford and Match Length in `.bgf` Imports (`NeonJudge-azw.11`):** Both now come from the move's XGID when it has one.
- **Silently Skipped `.xg` Records (`NeonJudge-azw.13`):** Unreadable records are counted and reported after the import. Any other parser error now fails the import instead of dropping moves.
- **Older Responses Overwriting Newer Ones (`NeonJudge-azw.18`):** Changing filters, benchmarks or sessions quickly could show the previous selection's data. Late responses are now dropped, and the blunder filter waits until typing pauses.
- **Wrong Price for Some Model Names (`NeonJudge-azw.28`):** Prices matched anywhere in a model name, so `turbo3` was billed as `o3`, and OpenRouter ids such as `anthropic/claude-opus-4.8` missed their price. Stored costs are unchanged.
- **Old Equity Loss Kept After a gnubg Analysis (`NeonJudge-azw.22`):** When gnubg did not list the played move, the loss from the previous engine stayed next to the new analysis. It is now cleared.
- **Timestamps Without a Timezone (`NeonJudge-azw.30`):** API times were UTC without saying so, so browsers read them as local time and a prompt version could show the wrong date near midnight. They now carry `+00:00`.
- **Slow Review Session Loading (`NeonJudge-azw.14`):** Loading a session worked out the position's legal moves again for every response. They are now computed once per position and roll, and the move generator no longer explores the same board twice, which was slowest on doubles. A 144-response session loads more than four times faster, with identical output.
- **Deleted Failure Modes Coming Back on Reviews (`NeonJudge-azw.3`):** Deleting a failure mode left its id on the reviews it tagged, and SQLite gave that id to the next new mode, which then started with the old tags and lowered Pass-All. Deleting now untags the reviews, analytics ignore unknown ids, and a mode from another benchmark is refused (`HTTP 422`, or skipped by bulk assign).
- **Match Page Failing on Old `.xg` Imports (`NeonJudge-azw.4`):** Matches imported by the first `.xg` parser could hold `NaN` percentages, which made `GET /api/matches/{id}/positions` return `HTTP 500`. Unreadable engine numbers are now stored as unknown, and existing rows are repaired once at startup. Re-import the match to get its real percentages.
- **Vision Board Always Showing Cube 1 (`NeonJudge-azw.5`):** The `vision_png` image now shows the same cube value and owner as the prompt text.
- **Imported Traces Checked Without the Fallback Contrast (`NeonJudge-azw.7`):** For items without a contrast move, imported traces, generated traces, the judge context and `export-inputs` now all use the same fallback (the first other engine candidate).
- **Misspelled Settings Silently Accepted (`NeonJudge-azw.8`):** Unknown values for `reveal_policy`, `severity`, `dataset_split`, `framing_mode`, prompt mode, board format, provider and judge splits now return `HTTP 422`. A `reveal_policy` typo used to create a session with the weaker `per_position` blinding. Labels on `import-traces` stay free-form.
- **Player Names in "Anonymized" Databricks Exports (`NeonJudge-azw.9`):** `export_databricks_capstone.py` now redacts every text column, including handles that only appear in quoted `.xg` filenames, and leaves out the `.xg` files because they contain the names. `--copy-sample-xg` adds them back, and the manifest reports how many are present. Re-run the export to replace an older one.
- **Browser Shortcuts Recording Verdicts (`NeonJudge-azw.1`):** With Cmd, Ctrl or Alt held, the review shortcuts still fired, so Cmd+F marked the active response `FAIL` and Cmd+P `PASS`. Key combinations are now left to the browser.
- **Provider Timeouts Stored as Empty Answers (`NeonJudge-azw.2`):** `httpx` timeouts and some dropped connections carry no message, so they were saved as successful empty responses and never retried. They are now reported as provider errors and retried like other transient failures, for experiment and LLM-as-Judge calls. Existing rows are unchanged.
- **Plural Die Numbers Hiding Wrong-Roll Moves (`#44`):** Since `#37`, any plural die number in a sentence ("13/7 leaves only 6s to hit") exempted a move this roll cannot make from `CODE_NO_ILLEGAL_MOVE`. A plural die number now exempts only the step it labels in the same clause ("absorb 3s, 2s (3/1)", "6s: 13/7"), and only at that die's distance. Re-scoring all 487 stored responses flags one more real error and clears nothing that `#37` fixed.
- **Blind-Session Side Channel in the Run List (`#42`):** `GET /api/experiments/runs` showed per-run `error_count`, `first_error` and `code_eval_pass_count` while a blind session was open, which paired with an unrevealed review's provider-error notice or code-check badge and revealed its model. These fields are now `null` (`aggregates_hidden: true`) for runs under open blind review, and the Experiment Runs table shows `hidden`.
- **Judge Scoring Its Own Few-Shot Examples (`#41`):** An LLM-as-Judge run also judged the `train` reviews it had been shown as few-shot examples with their human verdicts, inflating the default `all` (and `train`) TPR/TNR. Those reviews are now left out of the judged set.
- **Judge Runs Locking the Database (`#39`):** An LLM-as-Judge run opened its write transaction before calling the judge model and held SQLite's write lock until every call had returned, so saving review verdicts or storing experiment responses meanwhile failed with `database is locked`. The run and its verdicts are now written in one short transaction after the calls finish.
- **oMLX Key Leak & Cross-Site Requests (`#38`):** Other web pages could make the local backend send the stored oMLX API key to any host through `GET /api/experiments/omlx/models?base_url=…` (CORS hides responses but does not stop simple requests). The backend now refuses cross-site browser requests with `HTTP 403` before a route runs, and model discovery sends the stored key only to the configured `omlx_base_url`.
- **Unreadable gnubg Output Stored as an Analysis (`NeonJudge-azw.33`):** When `gnubg` answered without a readable move list, `POST /api/matches/positions/{id}/analyze-gnubg` stored an arbitrary legal move as the engine's best play and overwrote the earlier analysis. It now answers `HTTP 503` with the reason and leaves the stored analysis unchanged; positions without a legal move are still stored as `Cannot move`.

## [0.3.0] - 2026-12-20

External system trace evaluation for the Apple Silicon Backgammon Suite (`NeonDojo` → `NeonJudge`), Markdown rendering with preserved move/point cross-highlighting, centralized TOML configuration & `/api/meta`, hardened blinding & CORS, and backend throughput improvements.

### Added
- **External Trace Import & Benchmark Input Export (`#29`):** Added `GET /api/benchmarks/{id}/export-inputs` (`schema_version: "1.0"`, canonical 26-slot boards + candidates) and `POST /api/experiments/import-traces` (matching by `benchmark_item_id` or canonicalized `xgid`, `<think>` extraction, all 6 deterministic code checks, blind `choose_move` scoring, `prompt_label` fallback, and `imported` run badge) plus the **External System Traces (`NeonDojo` → `NeonJudge`)** card in `2. Experiment Runner`.
- **Markdown Trace Rendering with `Rendered | Raw .md` Toggle (`#28`):** Rendered formatted Markdown (headings, lists, bold/italic, inline code, tables) in `3. Open Coding Review` (`MarkdownResponse.tsx` & `markdownParser.ts`, 3 new Vitest tests) while slicing server-validated `move_spans` by exact character offset so hover chips and inline span annotations stay intact.
- **TOML Configuration, Externalized Judge Rubrics & `GET /api/meta` (`#31`):** Added `backend/neonjudge.toml` via `pydantic-settings` (overridable via `backend/.env` or env vars with `__` nesting), moved default LLM-as-Judge rubric prompts to `backend/app/prompts/judge/{overall,failure_mode}.md`, and added `GET /api/meta` so the frontend consumes version, board reps, `choose_move` guards, and default settings from one source of truth.
- **Cross-Suite Documentation Alignment (`#30`):** Documented the single-source-of-truth boundary between **NeonDojo** (production prompts & deterministic position facts) and **NeonJudge** (benchmarks, code checks, blinded review, Pass-All analytics, LLM-as-Judge) across `README.md`, `AGENTS.md`, and the Zensical handbook.

### Changed & Improved
- **Backend Performance & Concurrency (`#31`):** Pooled `httpx.AsyncClient` per event loop (closed on shutdown), shared `post_json` provider helper, concurrent LLM-as-Judge calls reusing runner retries and per-provider semaphores, SQL aggregation & eager-loading helpers (`backend/app/db/queries.py`), off-event-loop DB/PNG/code-check work in the orchestrator, cached PNG base64, in-memory cancel flag, and SQLite `PRAGMA synchronous=NORMAL` + `busy_timeout=5000`.

### Fixed
- **Contrast-Move Pip Counts in `CODE_PIP_MATH_OK` (`#32`):** Passed optional `contrast_move` to `run_code_checks` so exact post-contrast pip counts and pip differences (e.g., when the target move hits and the contrast move does not) are accepted as canonical instead of false-failing.
- **Blinding & CORS Hardening (`#31`):** Stripped `prompt_version_ablation` and `prompt_label` in analytics during open blind sessions, and restricted `CORSMiddleware` to configured `cors_origins` with `allow_credentials=False`.
- **Hover-Span Fraction Guard (`#27`):** Guarded bolded fractions (e.g., `**20/36**`) and empty steps in `classify_move_tokens` / `hover_spans`.

## [0.2.0] - 2026-12-19

First feature-complete release of the local-first Backgammon LLM Checkerplay Evaluation & Expert Review Studio.

### Added
- **Versioned Prompt Templates (`#24`):** Immutable checkerplay prompt versions (`v1`, `v2`, …) with a dedicated **Prompts** Library UI, CRUD API (`/api/prompts/*`), `prompt_template_ids` experiment matrix dimension, per-run prompt snapshotting, code-enforced placeholder & blind-mode validation, and **Prompt Version Ablation** analytics.
- **Blind Move-Selection Mode (`#21`):** Launch-only `choose_move` task (`Find the move (blind)`) that hides all engine candidates and equities (`position_only` enforced, `before_after_diff` excluded, arrow-free `vision_png`), parses `MOVE: <play>`, and scores moves deterministically by engine equity loss, Best Play %, and blunder rate (`≥ 0.080`).
- **Repeated Samples & 95% Confidence Intervals (`#20`):** Run `n_samples` (`1`, `3`, `5`, `10`) per position with Wilson score intervals and Kish design-effect (`n / deff`) correlation adjustment across all leaderboard and ablation pass rates.
- **Background Experiment Jobs (`#19`):** Asynchronous matrix execution with live progress polling, per-provider concurrency limits (`1` for local oMLX, `3` for cloud providers), exponential-backoff transient retries, **Cancel**, **Resume**, and startup `interrupted` recovery.
- **Binary LLM-as-Judge Lab (`#9`, `#11`):** Strictly binary `PASS`/`FAIL` JSON judge evaluator (`/api/judges/*`) calibrated exclusively on `train`-split few-shot examples, grounded in canonical point-by-point board state, computing standalone Judge TPR/TNR, Combined (Code + Judge) TPR/TNR, and FP/FN disagreements, included in Narrative Markdown, JSON, and CSV exports.
- **Two Built-In 18-Position Stratified Benchmarks (`#8`, `#11`):**
  - **Real XG Blunders Benchmark v2** (`POST /api/benchmarks/seed-xg-v2`): 18 authentic 13-point eXtreme Gammon tournament blunders (`6 train / 6 dev / 6 test`) across Crawford, Bar Entry, Bear-off, Cubed, Doubles/Blitz, and Midgame Contact.
  - **Stratified Benchmark v1** (`POST /api/benchmarks/seed-stratified`): 18 GNU Backgammon 2-ply positions (`6 train / 6 dev / 6 test`).
- **Real `.xg` Sample Corpus (`#10`):** 9 real 13-point eXtreme Gammon `.xg` matches in `sample_data/` (`2,884` XG-analyzed positions, `148` blunders `≥ 0.050`, `205` Crawford positions) verified in CI.
- **New Deterministic Code Checks (`#6`, `#11`):** Added `CODE_NON_EMPTY` (failing all checks on empty responses) and `CODE_PIP_DIRECTION_OK` (catching `PIP_RACE_FLIP` lead/deficit inversions with opponent-subject and conditional guards).
- **Fifth Board Representation (`#6`):** Added `structured_points` (point-by-point checker lists without raw XGID) to prevent XGID-decoding loops on reasoning models, plus an oMLX `enable_thinking` toggle.
- **Anthropic Claude 4.7+/5.x Adaptive Thinking, Effort & Current Pricing (`#23`):** Automatic adaptive thinking request shape (no `temperature` on 4.7+/5.x/Fable/Mythos), `effort` (`low`–`max`) setting grouped separately via `model_label`, refusal stop-reason detection, and longest-prefix pricing table.
- **Frontend Vitest Suite & Shared UI Primitives (`#15`, `#18`):** Added 22 Vitest unit tests (`boardGeometry.test.ts`, `moveTokenParser.test.ts`), split `ExpertReviewPage`, and extracted shared UI primitives.
- **Role-Based Handbook, Screenshots & End-to-End Walkthrough (`#25`):** Added v0.2.0 version badge to `README.md`, 4 dedicated role guides (`user-guide.md`, `ml-engineer-guide.md`, `developer-guide.md`, `testing-guide.md`), 7 high-resolution Studio screenshots (`docs/assets/screenshots/`), and a 7-stage illustrated End-to-End Evaluation Walkthrough (`docs/e2e-walkthrough.md`).

### Fixed
- **Test DB Isolation (`#24`):** Added `backend/tests/conftest.py` redirecting `DATA_DIR`, `DB_PATH`, and `RENDERS_DIR` to an isolated temp directory before app imports so `pytest` lifespan never mutates `backend/data/neonjudge.db` or interrupts live runs.
- **Blinding & Secret Redaction (`#11`, `#16`):** Closed model-identity leaks across Analytics, LLM-as-Judge, exports (`HTTP 403` during open blind sessions), thinking traces, rendered prompts, and image URLs; moved Gemini API key to `x-goog-api-key` header and redacted secrets from persisted errors.
- **Real Match Parsers & `gnubg` CLI (`#4`, `#7`, `#10`):** Aligned `.xg` binary parser with true eXtreme Gammon `SaveRecord` + `EngineStructBestMoveRecord` offsets (`PositionI` perspective swap, 0-based moves, `CubeEntry`, 2560-aligned zlib); hardened `.sgf`, `.mat`, `.bgf`, and `gnubg -t` parsing.
- **Move-Token Classifier & Code Checks (`#12`, `#14`, `#15`, `#22`):** Unified backend `classify_move_tokens` as the single source of truth for code checks and review hover chips; fixed token-level `CODE_TARGET_MENTIONED`, stopped flagging opponent/hypothetical-roll moves, and tightened after-board fallback distance checks.
- **Configurable Ports & Storage (`#5`, `#17`):** Defaulted backend to `:8001` (avoiding oMLX `:8000`) with configurable host/port env vars; compacted `positions.candidates_json` to store `steps` and reconstruct resulting boards on read.

## [0.1.0] - 2026-12-19

### Added
- Initial local-first **FastAPI + SQLite (WAL)** backend and **React 19 + TypeScript + Vite 6 + Tailwind CSS v4** frontend.
- Canonical 26-slot `BoardState`, XGID codec, legal move generator, and interactive SVG backgammon board with trajectory arrows and board–text cross-highlighting.
- Initial `.xg`, `.sgf`, `.mat`, and `.bgf` parsers, optional `gnubg -t` hook, and Demo Mock provider.
- Blinded Open Coding review workflow (`PASS`/`FAIL`, Open Coding journal, inline span annotations, keyboard shortcuts), Axial Coding taxonomy studio, deterministic code checks, Pass-All leaderboard, TPR/TNR validation, and Narrative Markdown / JSON / CSV exports.
- Zensical GitHub Pages handbook and GitHub Actions CI (`ci.yml`, `docs.yml`).

[Unreleased]: https://github.com/HendrikReh/NeonJudge/compare/v0.4.1...HEAD
[0.4.1]: https://github.com/HendrikReh/NeonJudge/releases/tag/v0.4.1
[0.4.0]: https://github.com/HendrikReh/NeonJudge/releases/tag/v0.4.0
[0.3.0]: https://github.com/HendrikReh/NeonJudge/releases/tag/v0.3.0
[0.2.0]: https://github.com/HendrikReh/NeonJudge/releases/tag/v0.2.0
[0.1.0]: https://github.com/HendrikReh/NeonJudge/commits/main
