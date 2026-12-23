<h1 id="neonjudge">
  <img src="assets/neonjudge-banner.svg" alt="NeonJudge — Backgammon LLM evals" width="100%">
</h1>

<p align="center">
  <img src="https://img.shields.io/badge/version-v0.4.1-7c3aed?style=flat" alt="Version: v0.4.1">
  <img src="https://img.shields.io/badge/status-experimental-f59e0b?style=flat" alt="Status: Experimental">
  <a href="https://github.com/HendrikReh/NeonJudge/actions/workflows/ci.yml"><img src="https://github.com/HendrikReh/NeonJudge/actions/workflows/ci.yml/badge.svg" alt="CI Tests"></a>
  <a href="https://github.com/HendrikReh/NeonJudge/actions/workflows/docs.yml"><img src="https://github.com/HendrikReh/NeonJudge/actions/workflows/docs.yml/badge.svg" alt="Documentation"></a>
  <a href="https://hendrikreh.github.io/NeonJudge/"><img src="https://img.shields.io/badge/docs-GitHub%20Pages-29ebd1?style=flat&logo=githubpages&logoColor=091019" alt="GitHub Pages Handbook"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ff4fa3?style=flat" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/React%2019-Vite%206-61dafb?style=flat&logo=react&logoColor=091019" alt="React 19 + Vite 6">
  <img src="https://img.shields.io/badge/Apple%20Silicon-oMLX%20Ready-1d1c42?style=flat&logo=apple&logoColor=white" alt="Apple Silicon oMLX">
</p>

**[Handbook](https://hendrikreh.github.io/NeonJudge/)** ·
[Quick start](#quick-start) ·
[End-to-End Walkthrough](docs/e2e-walkthrough.md) ·
[End-User Guide](docs/user-guide.md) ·
[ML Engineer Guide](docs/ml-engineer-guide.md) ·
[Developer Guide](docs/developer-guide.md) ·
[Tester & QA Guide](docs/testing-guide.md) ·
[API Reference](docs/api-reference.md) ·
[Changelog](CHANGELOG.md) ·
[AGENTS.md](AGENTS.md) ·
[License](LICENSE)

**NeonJudge is a local-first evaluation and expert-review studio for testing which LLMs best analyze and explain backgammon checkerplays.** Import real matches (`.xg`, `.sgf`, `.mat`, `.bgf`), run controlled prompt, effort, and board-representation experiments across **local Apple Silicon models via oMLX** and hyperscaler APIs, and conduct unbiased error analysis built around [Hamel Husain & Shreya Shankar's AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/).

Part of the **Apple Silicon Backgammon Suite** alongside **[NeonDojo](https://hendrikreh.github.io/neondojo/)** (study, play & production AI prompts/position facts), **[NeonGammon](https://hendrikreh.github.io/neongammon/)** (neural engine), and **[PureTD](https://hendrikreh.github.io/puretd/)** (self-play RL). Single source of truth: **NeonDojo** owns production prompts and deterministic position facts (`position_facts.rs`, `BASE_SYSTEM_PROMPT`), while **NeonJudge** owns benchmarks, 9 deterministic code checks, blinded Open → Axial Coding, Pass-All analytics, and Binary LLM-as-Judge.

<p align="center">
  <img src="docs/assets/screenshots/04-open-coding-review.png" alt="NeonJudge Review page — live board highlighting catching a hallucinated checker (22/19)" width="100%">
</p>
<p align="center">
  <em>Review: hovering an illegal move chip (<code>22/19</code>) immediately illuminates the hallucinated checker on the canonical SVG board. See all 7 illustrated stages across the Studio in the <a href="docs/e2e-walkthrough.md">End-to-End Eval Walkthrough</a>.</em>
</p>

---

## Documentation by Role

| Role | Start Here | What It Covers |
| :--- | :--- | :--- |
| **Illustrated Walkthrough** | [End-to-End Eval Walkthrough](docs/e2e-walkthrough.md) | Complete 7-stage visual tour across every Studio screen — from real `.xg` match import to calibrated LLM-as-Judge and report export |
| **Backgammon Evaluator (End-User)** | [End-User Guide](docs/user-guide.md) | Setup, importing matches or built-in stratified benchmarks, Prompt Library, running matrices, blinded Open → Axial Coding, and exporting reports |
| **Machine Learning Engineer** | [ML Engineer Guide](docs/ml-engineer-guide.md) | Controlled ablations (models, effort, prompt versions, board reps), oMLX & Claude 5.x tuning, Wilson/Kish 95% CIs, blind `choose_move` equity scoring, and train-only LLM-as-Judge calibration |
| **Developer / Contributor** | [Developer Guide](docs/developer-guide.md) | Architecture, 6 core eval invariants, canonical 26-slot `BoardState` & XGID contract, shared move-token classifier, background jobs, schema evolution, and Beads workflow |
| **Tester / QA Engineer** | [Tester & QA Guide](docs/testing-guide.md) | Automated suites (pytest, Vitest, linters, strict docs), temp-DB test isolation (`conftest.py`), CI-independence rules, real `.xg` corpus testing, and manual UI/blinding QA checklists |

**Deep-Dive Reference Docs:**
[Evaluation Methodology](docs/methodology.md) ·
[Expert Review & Axial Coding](docs/review-guide.md) ·
[Case Study: Session #6 (Qwen4 vs. Sonnet)](docs/case-study-session6.md) ·
[Providers, oMLX & Prompt Matrix](docs/providers.md) ·
[Match Formats & `gnubg`](docs/formats.md) ·
[API & SQLite Schema Reference](docs/api-reference.md)

---

## Why NeonJudge?

General LLM benchmarks do not tell you whether a model hallucinates checkers on empty points, suggests moves onto opponent-blocked points, flips pip-race leads into deficits, ignores Crawford / Gammon-Go / DMP match scores, or actually coaches a human player clearly.

- **Four match formats + built-in stratified benchmarks:** Parse `.xg` (genuine eXtreme Gammon `RGMH` + `SaveRecord` / `EngineStructBestMoveRecord` binaries, verified across 9 real 13-pt matches in `sample_data/`), `.sgf` (GNU Backgammon), `.mat` (Jellyfish), and `.bgf` (BGBlitz), with optional local `gnubg -t` CLI analysis and one-click **Stratified v1 (GNUbg 2-ply)** and **Real XG Blunders v2** (`6 train / 6 dev / 6 test`) seeders.
- **Controlled experiment matrix & external trace import:** Compare **Models** (oMLX auto-discovery + Anthropic Claude 4.x/5.x with `effort`, OpenAI, Gemini, OpenRouter, Demo Mock) × **Versioned Prompt Templates** × **Prompt Modes** (`Position-Only` vs. `Engine-Grounded`) × **5 Board Representations** (`Structured Points`, `Structured XGID`, `ASCII Board`, `Before+After Diff`, `Vision PNG`) × **Repeated Samples (`n`)** with background progress polling, retries, cancel, and resume — or use the **Responses from another app** card (**Export positions (.json)** / **Import responses (.json)**) and REST endpoints (`GET /api/benchmarks/{id}/export-inputs`, `POST /api/experiments/import-traces`) to score finished production traces from **NeonDojo** (tagged with an `imported` badge in **Experiment Runs**).
- **Two evaluation tasks:** Explain the engine's best move (`single_best` / `contrast`) **or** **Blind Move Selection (`choose_move`)** scored deterministically by engine equity loss and blunder rate without leaking candidates.
- **Deterministic code-based evaluators first:** Automatically verify every generated or imported response with 9 zero-cost checks (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`) feeding both code evals and interactive hover chips from one classifier.
- **Binary Pass/Fail, Open → Axial Coding, and Binary LLM-as-Judge:**
  - Grade strictly blinded traces with **`PASS (P)`** / **`FAIL (F)`**, toggle between formatted **Rendered** Markdown and **Raw `.md`**, journal the primary failure (`E`), tag non-model/prompt issues, and highlight exact offending text spans.
  - Hover any move or point mention (`8/5*`, `24/21`, `5-point`) in prose to illuminate it on the sticky SVG board — illegal moves pulse red immediately.
  - Cluster Open Coding journals into an emergent **Failure Taxonomy** (`Blocker` vs. `Tolerable`), calibrate **Binary LLM-as-Judges** using strictly `train`-split few-shot examples, and track **Blocker Pass-All %**, **Full Pass-All %** with **95% Wilson/Kish confidence intervals**, and **Judge / Combined TPR & TNR** across `train`/`dev`/`test` splits.
  - Export complete **Narrative Error Analysis Reports (`.md`)**, JSON bundles, or CSVs (enforced locked while blind sessions are open).

---

## Quick start

### 1. Start the Backend (FastAPI + SQLite)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m app.main
```

Defaults to `http://127.0.0.1:8001` so it does not collide with local oMLX on `:8000` (configure non-secret defaults in `backend/neonjudge.toml` or override via `BACKEND_HOST` / `BACKEND_PORT` in `backend/.env`).

### 2. Start the Frontend (React 19 + Vite 6 + Tailwind v4)

```bash
cd frontend
npm install
npm run dev
```

Defaults to `http://localhost:5173` proxying `/api` to `http://127.0.0.1:8001` (override via `VITE_PORT`, `VITE_BACKEND_PORT`, or `VITE_API_TARGET`). Open `http://localhost:5173` and click **Load demo workspace** (or load **Real tournament blunders** under **Sample sets…** on the **Positions** page) to walk through the complete blinded **Open Coding → Axial Coding → Pass-All & TPR/TNR** loop immediately.

Press `Ctrl+C` in each terminal to stop. See [Stop, restart and update](docs/user-guide.md#stop-restart-and-update) for starting again and installing a new version.

### 3. Connect Local oMLX (Apple Silicon) or Hyperscalers

Start your local oMLX server (e.g., `http://127.0.0.1:8000/v1` for the Apple Silicon oMLX+Splash+DFlash2+Qwen4 setup, or `backend/app/config.py`'s default `http://127.0.0.1:8080/v1`), set `OMLX_BASE_URL` / `OMLX_API_KEY` (or `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY`) in gitignored `backend/.env` or on the **Experiments** page, and click **Find local models** to pull loaded MLX models automatically with live `tokens/sec` and `$0` local cost.

---

## Keyboard-First Trace Review

| Key | Action |
| :--- | :--- |
| `P` / `F` | Mark active trace **PASS** or **FAIL** |
| `U` | Next ungraded response, in any position |
| `N` / `→` / `←` | Next / previous blinded response |
| `J` / `K` | Next / previous position |
| `E` | Write a note (`Esc` to leave it) |
| `B` / `A` | Toggle **Before** / **After** move board state |
| `V` | Toggle checker trajectory arrows overlay |
| `O` | Flip Home Board (**Right** ↔ **Left**) |
| `R` | Rank and reveal |
| `?` | Help |

---

## Testing & Docs Build

```bash
# Backend unit & API workflow tests (isolated temp DB via tests/conftest.py)
backend/.venv/bin/pytest -v backend/tests

# Frontend typecheck, Vitest unit tests & production bundle
npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build

# Zensical GitHub Pages handbook (strict link & anchor check)
pip install -r requirements-docs.txt
zensical build --clean --strict
```

---

## License

MIT License — see [LICENSE](LICENSE).
