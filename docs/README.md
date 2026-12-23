---
hide:
  - navigation
  - toc
---

<div class="handbook-hero" id="neonjudge-documentation" markdown="1">

Evaluation handbook · v0.4.1

# NeonJudge

Evaluate local Apple Silicon (**oMLX**) and hyperscaler LLMs on backgammon checkerplay analysis and move selection with deterministic code checks, blinded binary review, Axial Coding, and train-calibrated LLM-as-Judges.

[Quick start](#run-neonjudge-locally) [End-to-End Walkthrough](e2e-walkthrough.md)

</div>

<div class="paths" markdown="1">

## Choose your path

- [End-to-End Eval Walkthrough](e2e-walkthrough.md) Follow a complete illustrated evaluation cycle across all 6 Studio screens — from real `.xg` match import to calibrated LLM-as-Judge and report export.
- [End-User Guide (Evals)](user-guide.md) Quick reference for importing matches or built-in stratified benchmarks, blinded trace review (`P`/`F`/`N`/`E`), Axial Coding, and exports.
- [ML Engineer Guide](ml-engineer-guide.md) Run controlled Model × Effort × Prompt Version × Board Rep matrices, blind `choose_move` equity scoring, Wilson/Kish 95% CIs, and train-only LLM-as-Judge calibration.
- [Developer Guide](developer-guide.md) Architecture, 6 evaluation invariants, canonical 26-slot `BoardState`, shared move-token classifier, background job runner, and schema migrations.
- [Tester &amp; QA Guide](testing-guide.md) Automated `pytest`, Vitest, linter and strict Zensical docs checks, isolated temp-DB `conftest.py`, 9 real `.xg` fixtures, and live QA checklists.

</div>

<div class="walkthrough" markdown="1">

## Run NeonJudge locally

NeonJudge runs as a local FastAPI + SQLite backend (`:8001`, avoiding oMLX on `:8000`; configure `OMLX_BASE_URL` in `backend/.env` to override the `:8080/v1` default) alongside a React 19 + Vite 6 frontend (`:5173`) so your matches, prompts, and oMLX inferences stay on your Mac.

```sh
git clone https://github.com/HendrikReh/NeonJudge.git
cd NeonJudge/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m app.main
```

In a second terminal, launch the frontend:

```sh
cd NeonJudge/frontend
npm install
npm run dev
```

Open `http://localhost:5173` and click **Load demo workspace** — or load **Real tournament blunders** under **Sample sets…** on the **Positions** page — to walk through the complete blinded **Open Coding → Axial Coding → Pass-All & TPR/TNR** loop.

Press `Ctrl+C` in each terminal to stop. See [Stop, restart and update](user-guide.md#stop-restart-and-update) for starting again and installing a new version.

## Run automated verification

```sh
backend/.venv/bin/pytest -v backend/tests
npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build
zensical build --clean --strict
```

</div>

<div class="directory" markdown="1">
<div markdown="1">

## Guides by Role

- [End-to-End Eval Walkthrough](e2e-walkthrough.md) — illustrated 7-stage tutorial covering every screen from real `.xg` import to LLM-as-Judge calibration.
- [End-User Guide (Backgammon Evals)](user-guide.md) — concise studio workflow reference for backgammon experts and evaluators.
- [Machine Learning Engineer Guide](ml-engineer-guide.md) — experiment design, oMLX &amp; Claude 5.x tuning, CIs, and judge TPR/TNR.
- [Developer Guide](developer-guide.md) — system invariants, board/XGID contracts, prompt snapshots, and contribution workflow.
- [Tester &amp; QA Guide](testing-guide.md) — CI gates, test DB isolation, real `.xg` test corpus, and manual QA checklists.

## Evaluation Reference

- [Methodology (Hamel Evals FAQ)](methodology.md) — binary Pass/Fail, 9 code checks, `choose_move`, Axial Coding, and LLM-as-Judge TPR/TNR.
- [Expert Review &amp; Axial Coding](review-guide.md) — interactive SVG board, cross-highlighting, blinding rules, and shortcuts.
- [Case Study: Session #6 (Qwen4 vs. Sonnet 5.5)](case-study-session6.md) — real blinded 54-trace evaluation exposing code-check false positives, 7 axial failure modes, NeonDojo `facts v1.1 + explainer v3`, and local Qwen4 vs. Sonnet lessons.
- [Providers, oMLX &amp; Prompts](providers.md) — oMLX discovery, Claude 4.7+/5.x effort, versioned prompts, and 5 board reps.
- [Match Formats &amp; gnubg](formats.md) — `.xg`, `.sgf`, `.mat`, `.bgf`, built-in stratified benchmarks, and `gnubg -t`.

</div>
<div markdown="1">

## Architecture &amp; API

- [API &amp; Schema Reference](api-reference.md) documents every FastAPI endpoint and SQLite table.
- [Design &amp; Architecture Spec](design_and_architecture_spec.md) contains the full system design.

## Apple Silicon Backgammon Suite

[NeonDojo](https://hendrikreh.github.io/neondojo/) ·
[NeonGammon](https://hendrikreh.github.io/neongammon/) ·
[PureTD](https://hendrikreh.github.io/puretd/) ·
[GitHub Repository](https://github.com/HendrikReh/NeonJudge)

</div>
</div>
