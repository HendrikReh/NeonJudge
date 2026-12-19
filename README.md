<h1 id="neonjudge">
  <img src="assets/neonjudge-banner.svg" alt="NeonJudge — Backgammon LLM evals" width="100%">
</h1>

<p align="center">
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
[Evaluation methodology](docs/methodology.md) ·
[Expert review UX](docs/review-guide.md) ·
[Providers & oMLX](docs/providers.md) ·
[AGENTS.md](AGENTS.md) ·
[License](LICENSE)

**NeonJudge is a local-first evaluation and expert-review studio for testing which LLMs best explain backgammon checkerplays.** Import real matches (`.xg`, `.sgf`, `.mat`, `.bgf`), run controlled prompt and board-representation experiments across **local Apple Silicon models via oMLX** and hyperscaler APIs, and conduct unbiased error analysis built around [Hamel Husain & Shreya Shankar's AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/).

Part of the **Apple Silicon Backgammon Suite** alongside **[NeonDojo](https://hendrikreh.github.io/neondojo/)** (study & play), **[NeonGammon](https://hendrikreh.github.io/neongammon/)** (neural engine), and **[PureTD](https://hendrikreh.github.io/puretd/)** (self-play RL).

---

## Why NeonJudge?

General LLM benchmarks do not tell you whether a model hallucinates checkers on empty points, suggests moves onto opponent-blocked points, ignores Gammon-Go / DMP match scores, or actually coaches a human player clearly.

- **Four match formats:** Parse `.xg` (eXtreme Gammon binary), `.sgf` (GNU Backgammon), `.mat` (Jellyfish), and `.bgf` (BGBlitz), with an optional local `gnubg -t` CLI hook for unanalyzed games.
- **Controlled experiment matrix:** Compare **Models** (oMLX auto-discovery + OpenAI, Anthropic, Gemini, OpenRouter, Demo Mock) × **Prompt Modes** (`Position-Only` vs. `Engine-Grounded`) × **Board Representations** (`Structured XGID`, `ASCII Board`, `Before+After Diff`, `Vision PNG`).
- **Deterministic code-based evaluators first:** Automatically verify every LLM output for illegal/blocked moves, ghost checkers, target-move coverage, and pip-count mismatches—and sort likely-failing traces first in the review queue.
- **Binary Pass/Fail & Open → Axial Coding (No 1–5 Likert scales):**
  - Grade blinded traces fast with **`PASS (P)`** / **`FAIL (F)`**, journal the first/primary failure (`E`), tag non-model/prompt issues, and highlight exact text spans.
  - Hover any move or point mention (`8/5*`, `24/21`, `5-point`) in an LLM's prose to illuminate it on the sticky SVG board—illegal moves pulse red immediately.
  - Cluster Open Coding journals into an emergent **Failure Taxonomy** (`Blocker` vs. `Tolerable`) in the **Axial Coding Studio**.
  - Track **Blocker Pass-All %**, **Full Pass-All %**, **TPR / TNR Code-Evaluator Validation** across `train`/`dev`/`test` splits, and export a **Narrative Error Analysis Report (`.md`)**, JSON bundle, or CSV.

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

Defaults to `http://127.0.0.1:8001` so it does not collide with local oMLX on `:8000` (override via `BACKEND_HOST` / `BACKEND_PORT` in `backend/.env`).

### 2. Start the Frontend (React + Vite + Tailwind)

```bash
cd frontend
npm install
npm run dev
```

Defaults to `http://127.0.0.1:5173` proxying `/api` to `http://127.0.0.1:8001` (override via `VITE_PORT`, `VITE_BACKEND_PORT`, or `VITE_API_TARGET`). Open `http://localhost:5173` and click **Seed Demo Workspace** to walk through the complete blinded **Open Coding → Axial Coding → Pass-All & TPR/TNR** loop immediately, or upload `sample_data/demo_match.mat` (or your own `.xg`/`.sgf`/`.mat`/`.bgf` matches).

### 3. Connect Local oMLX (Apple Silicon)

Start your local oMLX server (e.g. `http://127.0.0.1:8000/v1` or `:8080/v1`), configure `OMLX_BASE_URL` and `OMLX_API_KEY` in `backend/.env` (or in **2. Experiment Runner**), and click **Discover** to pull loaded MLX models automatically with live `tokens/sec` and latency telemetry (`$0` local cost).

---

## Keyboard-First Trace Review

| Key | Action |
| :--- | :--- |
| `P` / `F` | Mark active trace **PASS** or **FAIL** |
| `N` / `→` / `←` | Next / previous blinded response |
| `E` | Focus the Open Coding journal input |
| `B` / `A` | Toggle **Before** / **After** move board state |
| `V` | Toggle checker trajectory arrows overlay |
| `O` | Flip Home Board (**Right** ↔ **Left**) |
| `R` | Open Per-Position Ranking & Unblinding modal |

---

## Testing & Docs Build

```bash
# Backend unit & API workflow tests
backend/.venv/bin/pytest -v backend/tests

# Frontend typecheck & production bundle
npm --prefix frontend run typecheck && npm --prefix frontend run build

# Zensical GitHub Pages handbook (strict link & anchor check)
pip install -r requirements-docs.txt
zensical build --clean --strict
```

---

## License

MIT License — see [LICENSE](LICENSE).
