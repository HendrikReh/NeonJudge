# Tester & QA Guide

This guide covers NeonJudge's automated test architecture, database isolation guarantees, CI verification gates, real match corpus testing, and manual QA checklists.

## 1. Automated Verification Commands

Every pull request must pass all three verification gates on Linux (`ubuntu-latest`) without requiring local `gnubg`, oMLX, or cloud API keys:

```bash
# 1. Backend lint (Ruff) and unit & API workflow suite
cd backend
.venv/bin/ruff check .
.venv/bin/pytest -v tests

# 2. Frontend ESLint (React hook rules), TypeScript check, Vitest unit suite & Vite production bundle
cd frontend
npm run lint
npm run typecheck
npm test
npm run build

# 3. Strict documentation link & anchor validation
python3 -m pip install -r requirements-docs.txt
zensical build --clean --strict
test -s site/index.html
```

---

## 2. Database Isolation Guarantee (`conftest.py`)

`backend/tests/conftest.py` runs **before any `app.*` module is imported** and redirects `DATA_DIR`, `DB_PATH`, and `RENDERS_DIR` to a per-run temporary directory (`neonjudge-pytest-*`, cleaned up via `atexit`):

- Even tests that run the full FastAPI `lifespan` (`with TestClient(app) as client:`) execute `init_db()` and `mark_interrupted_runs()` exclusively against the temporary SQLite file.
- Running `pytest` while a live NeonJudge backend is executing long-running experiments will **never** mark live runs as `interrupted` or mutate `backend/data/neonjudge.db`.
- This invariant is guarded by `backend/tests/test_db_isolation.py`.

---

## 3. Automated Test Suite Coverage Map

### Backend (`backend/tests/`)

| Test Module | What It Verifies |
| :--- | :--- |
| `test_board_and_moves.py` | 26-slot canonical `BoardState`, pip math, XGID encode/decode round-trip parity, legal move generation, bar entry, forced moves |
| `test_parsers.py` | `.mat` (including Crawford lifecycle), `.sgf` (real GNUBG `A[...]` nodes + bit-for-bit MAT parity), `.bgf` (gzip XML, JSON, Smile-binary error), `.xg` (synthetic RGMH+thumbnail + **all 9 real 13-pt `.xg` matches in `sample_data/`**, 2,884 XG-analyzed positions, and end-to-end `/api/matches/import`) |
| `test_gnubg_cli.py` | Mocked `gnubg -t` CLI parsing (`-0.0` normalization, bear-offs, doubles, dancing, XGID normalization, `/analyze-gnubg` endpoint) |
| `test_stratified_benchmark.py` | Integrity, legality, archetype coverage, and 6/6/6 splits for both Stratified v1 (GNUbg 2-ply) and Real XG Blunders v2, plus `/seed-stratified` and `/seed-xg-v2` endpoints |
| `test_code_evals_and_prompts.py`, `test_reply_rolls.py` | All 9 deterministic code checks (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`), opponent/hypothetical-roll guards, after-board distance check, prompt-mode isolation, all 5 board representations, oMLX `enable_thinking` & HTTP error parsing |
| `test_move_spans.py` | Shared backend move-token classifier contract (matches frontend Vitest fixture; regenerate via `UPDATE_FIXTURES=1 pytest tests/test_move_spans.py`) |
| `test_choose_move.py` | Blind `choose_move` launch guards (`position_only` only, `before_after_diff` blocked, no answer leakage), `MOVE:` parsing, resulting-board matching, equity-loss & blunder scoring |
| `test_prompt_templates.py` | Immutable prompt versioning (`v1`, `v2`, …), placeholder validation, `choose_move` anti-leakage, deletion without breaking historical run snapshots, analytics grouping |
| `test_anthropic_runner.py` | Claude 4.7+/5.x/Fable/Mythos adaptive thinking request shape (no `temperature`), legacy Claude sampling shape, `output_config.effort`, `stop_reason == "refusal"` handling, longest-prefix pricing, `model_label` effort grouping |
| `test_provider_registry.py` & `test_runner_secrets.py` | Shared provider dispatch across orchestrator & judge; API key redaction in persisted errors (including Gemini header auth) |
| `test_experiment_jobs.py` | Background job queuing, progress tracking, per-provider concurrency, transient retries, cancel, resume, and startup `mark_interrupted_runs` |
| `test_import_traces.py` | External trace round-trip (`GET /api/benchmarks/{id}/export-inputs` `schema_version: "1.0"`, `POST /api/experiments/import-traces` matching by `benchmark_item_id` or canonicalized `xgid`, duplicate/unmatched `422` errors, `choose_move` isolation & scoring, all 9 deterministic code checks, `prompt_label` fallback, and `imported` run metadata) |
| `test_samples_and_ci.py` & `test_metrics.py` | Repeated `n_samples`, Wilson score intervals, Kish design effect (`n / deff`), and shared confusion-matrix TPR/TNR math |
| `test_llm_judge.py` | Binary JSON verdict parsing, strict `train`-only few-shot anti-leakage, few-shot reviews never judged or scored, canonical board grounding, standalone + combined TPR/TNR & disagreements, `/api/judges/*` routes, and Narrative/JSON/CSV judge exports |
| `test_judge_write_lock.py` | Another session can save review verdicts while LLM-as-Judge calls are pending (no SQLite write lock held across judge calls) |
| `test_blinding.py` & `test_api_hamel_workflow.py` | Server-side identity stripping across reviews, analytics, judges, and exports (`HTTP 403` during open blind sessions and on `strict_blind` per-position reveal), run-list error/pass counts hidden for runs under open blind review; end-to-end Hamel workflow |
| `test_analysis_helpers.py` & `test_export_target.py` | Compact candidate storage (`resulting_board` reconstruction from `steps`) and consistent target-move fallback in CSV exports |
| `test_config_and_api_meta.py` | `backend/neonjudge.toml` loading + env overrides (`__`), `GET /api/meta` contract, restricted CORS origins, and externalized judge prompt files |
| `test_cross_site_guard.py` | Cross-site browser requests (`Sec-Fetch-Site`, foreign or `null` `Origin`) refused with `HTTP 403` before any outbound call; configured origins, the Vite proxy and non-browser clients still served; the stored oMLX key sent only to the configured `omlx_base_url` |
| `test_legal_move_speed.py` | The pruned legal-move generator finds exactly the boards an unpruned search finds; legal moves are computed once per position and roll |
| `test_review_findings.py` | Failure-mode deletion untags reviews, `NaN` candidate repair, cube shown in the vision PNG, fallback contrast for imported traces, `HTTP 422` for unknown enum values |
| `test_review_findings_p3.py` | Atomic board PNGs, starter failure modes and their aliases, `.bgf` metadata, failed-run errors (stored, redacted, hidden while blind), skipped `.xg` records, annotation/ranking responses, fixed query counts in Axial Coding, position filters, key redaction, `neonjudge.toml` and code default parity, price lookup |
| `test_review_findings_p4.py` | Equity loss replaced by a gnubg analysis, list endpoints counted in SQL, seeded alias order when creating a session, UTC offset on every timestamp, packages without import side effects |
| `test_db_isolation.py` | Verifies `pytest` and FastAPI lifespan never touch `backend/data/neonjudge.db` |

### Frontend (Vitest, `frontend/src/`)

- `board/boardGeometry.test.ts`: SVG coordinate math and Right ↔ Left home-board orientation flips.
- `board/moveTokenParser.test.ts`: Rendering backend `move_spans` (using the shared fixture generated from `test_move_spans.py`) and client-side point-reference hover parsing (`5-point`, `bar point`, `midpoint`).
- `review/markdownParser.test.ts`: Block/inline Markdown parsing, `sliceMoveSpans` character-offset preservation, and hover-chip integrity across `Rendered` vs. `Raw .md` prose.
- `review/reviewState.test.ts`: Swapping updated reviews into the open session without a reload.
- `hooks/latest.test.ts`: Slow, older responses never overwrite newer ones.

---

## 4. Real `.xg` Test Corpus

`sample_data/` includes **9 real 13-point eXtreme Gammon `.xg` matches** totaling **2,884 XG-analyzed positions**, **148 blunders (`≥ 0.050`)**, and **205 Crawford positions**. `test_parse_all_real_sample_data_xg_matches_and_api_import` runs on every CI build to guarantee zero regressions in binary parsing, perspective swapping (`ActiveP == -1`), cube tracking, and legal-move parity.

---

## 5. Manual & Live QA Checklists

Use these checklists when testing live UI workflows or real LLM providers locally:

### Blindness & Security QA
- [ ] Create a `strict_blind` session and verify `POST /api/reviews/sessions/{id}/items/{item_id}/reveal` returns `HTTP 403`.
- [ ] While any blind session is open, confirm `5. Pass-All & TPR/TNR` hides per-model leaderboard/ablations and `GET /api/export/session/{id}/narrative.md` returns `HTTP 403`.
- [ ] Confirm unrevealed reviews omit `model_id`, `model_provider`, `rendered_prompt_text`, `rendered_image_url`, and `thinking_trace`.
- [ ] Trigger a bad API key error and verify the raw key never appears in SQLite or UI error banners.

### Interactive Review & SVG Board QA
- [ ] Verify keyboard shortcuts (`P`, `F`, `N`, `→`, `←`, `E`, `B`, `A`, `V`, `O`, `R`) work cleanly and do not fire while typing inside inputs/textareas (pressing `E` focuses the Open Coding journal without inserting a literal `e`).
- [ ] Hover valid move chips (green/blue highlight + arrows on SVG board) and illegal move chips (red pulse + reason banner matching `CODE_NO_ILLEGAL_MOVE` / `CODE_NO_GHOST_CHECKER`).
- [ ] Toggle **`Rendered` | `Raw .md`** in the Open Coding Review header and verify Markdown formatting (headings, lists, bold/italic, inline code, tables) preserves exact move/point hover chips and inline text selection.
- [ ] Select prose to create and delete inline span annotations.

### Prompt Library, External Trace Import & Background Runner QA
- [ ] In **Prompts**, create a prompt (`v1`), edit and save as `v2`, confirm invalid placeholders (e.g. `{target_move}` in `task_choose`) return a clear `422` validation message, delete `v1`, and verify past runs keep their original `prompt_label` and rendered prompt snapshot.
- [ ] In **2. Experiment Runner**, select multiple prompt versions, verify the `Run N Experiment(s)` matrix counter multiplies accurately, launch background jobs, and test **Cancel** → **Resume**.
- [ ] In **2. Experiment Runner**, use the **External System Traces (NeonDojo → NeonJudge)** card to click **Export Inputs (.json)** (`schema_version: "1.0"`), import a trace JSON via **Import Traces (.json)**, and verify the new run appears with the **`imported`** badge, `prompt <prompt_label>`, and full deterministic code checks.

### Live Provider Smoke QA (Optional Local Workstation)
- [ ] **oMLX:** Discover loaded model, run with `structured_points` + `max_tokens=4096`, verify `tokens/sec`, `$0.000` cost, and separated thinking trace.
- [ ] **Anthropic Claude 5.x:** Run with `effort` set (e.g. `medium` and `high`), verify `model_label` separates efforts in Analytics, summarized thinking appears in Trace Details, and cost matches `MODEL_PRICING_PER_1M`.
