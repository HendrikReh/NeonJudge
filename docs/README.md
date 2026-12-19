---
hide:
  - navigation
  - toc
---

<div class="handbook-hero" id="neonjudge-documentation" markdown="1">

Evaluation handbook

# NeonJudge

Evaluate local Apple Silicon (**oMLX**) and hyperscaler LLMs on backgammon checkerplay explanations with deterministic code checks, blinded binary review, and Axial Coding.

[Quick start](#run-neonjudge-locally) [Methodology](methodology.md)

</div>

<div class="paths" markdown="1">

## Start evaluating

- [Run a controlled matrix](providers.md) Compare local oMLX models against hyperscalers across Position-Only vs. Engine-Grounded modes and 4 board representations.
- [Review blinded traces](review-guide.md) Use board–text cross-highlighting, keyboard shortcuts (`P`/`F`/`N`/`E`), and Open Coding journals to catch hallucinations in seconds.
- [Measure Pass-All &amp; TPR/TNR](methodology.md) Cluster failure notes in Axial Coding, inspect Pass-All rates, and validate code checks against human verdicts across `train`/`dev`/`test` splits.

</div>

<div class="walkthrough" markdown="1">

## Run NeonJudge locally

NeonJudge runs as a local FastAPI + SQLite backend alongside a React + Vite frontend so your matches, prompts, and oMLX inferences never need to leave your Mac.

```sh
git clone https://github.com/HendrikReh/NeonJudge.git
cd NeonJudge/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

In a second terminal, launch the frontend:

```sh
cd NeonJudge/frontend
npm install
npm run dev
```

Open `http://localhost:5173` and click **Seed Demo Workspace** to populate three championship positions, deterministic code-check results, and a blinded Open Coding review session.

## Run automated verification

```sh
backend/.venv/bin/pytest -v backend/tests
npm --prefix frontend run typecheck && npm --prefix frontend run build
zensical build --clean --strict
```

</div>

<div class="directory" markdown="1">
<div markdown="1">

## Evaluation Guide

- [Methodology (Hamel Evals FAQ)](methodology.md) explains binary Pass/Fail verdicts, Open → Axial Coding, Pass-All metrics, and TPR/TNR validation.
- [Expert Review &amp; Axial Coding](review-guide.md) covers the interactive SVG board, cross-highlighting, inline span tagging, and keyboard shortcuts.
- [Providers, oMLX &amp; Prompts](providers.md) details local oMLX discovery, hyperscaler APIs, and the 4 board representation experiments.
- [Match Formats &amp; gnubg](formats.md) covers `.xg`, `.sgf`, `.mat`, `.bgf` ingestion and optional `gnubg -t` auto-analysis.

</div>
<div markdown="1">

## Reference &amp; Suite

- [API &amp; Schema Reference](api-reference.md) documents every FastAPI endpoint and SQLite table.
- [Design &amp; Architecture Spec](design_and_architecture_spec.md) contains the full system design.
- [Implementation Plan](implementation_plan.md) maps every module and verification step.

## Apple Silicon Backgammon Suite

[NeonDojo](https://hendrikreh.github.io/neondojo/) ·
[NeonGammon](https://hendrikreh.github.io/neongammon/) ·
[PureTD](https://hendrikreh.github.io/puretd/) ·
[GitHub Repository](https://github.com/HendrikReh/NeonJudge)

</div>
</div>
