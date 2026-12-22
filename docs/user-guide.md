# End-User Guide — Backgammon LLM Evaluations

This guide walks backgammon experts, coaches, and evaluators through running an end-to-end checkerplay evaluation in **NeonJudge** — from importing matches to grading blinded traces, building an emergent failure taxonomy, and exporting your findings report. For a full illustrated narrative following real `.xg` blunders across every screen, see the [Complete End-to-End Evaluation Walkthrough](e2e-walkthrough.md).

## 1. Starting the Studio Locally

NeonJudge runs entirely on your machine (FastAPI + SQLite on `:8001`, React UI on `:5173`) so your matches, annotations, and local **oMLX** inferences stay private.

```bash
# Terminal 1 — Backend API (http://127.0.0.1:8001)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m app.main

# Terminal 2 — Frontend Studio (http://127.0.0.1:5173)
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. If you just want to try the full workflow in 60 seconds without configuring any model API key, click **Seed Demo Workspace** in the top bar.

!!! tip "Port configuration"
    NeonJudge defaults to backend port `8001` so it will not collide with a local oMLX server on `8000` (while `backend/app/config.py`'s fallback `OMLX_BASE_URL` is `http://127.0.0.1:8080/v1`, override `OMLX_BASE_URL=http://127.0.0.1:8000/v1` in `backend/.env` or **2. Experiment Runner** for `:8000` oMLX setups). Override backend/frontend ports via `BACKEND_PORT` in `backend/.env` and `VITE_BACKEND_PORT` (or `VITE_API_TARGET`) when running Vite.

---

## 2. Step 1 — Import Matches & Curate an Eval Set (`1. Import & Picker`)

You have three ways to populate positions:

1. **One-click built-in stratified benchmarks (recommended starting point):**
   - **Load Real XG Blunders v2 (18):** 18 authentic 13-point tournament checkerplay blunders from real eXtreme Gammon `.xg` matches, balanced across `6 train / 6 dev / 6 test` covering Crawford, Cubed, Bar Entry, Bear-off, Doubles/Blitz, and Midgame Contact.
   - **Load Stratified v1 (GNUbg):** 18 GNU Backgammon 2-ply positions (`6 train / 6 dev / 6 test`) spanning Opening, Blitz, Prime, Holding, Bear-off, Gammon-Go, Gammon-Save, Crawford, and DMP.
2. **Upload your own matches:** Drop `.xg`, `.sgf`, `.mat`, or `.bgf` files (see [Match Formats & gnubg](formats.md)).
3. **Filter & bookmark positions:**
   - Enable **Hide forced moves**, **Contact only**, and set **Min blunder** (e.g., `0.05` equity loss) to isolate instructive positions.
   - For unanalyzed `.mat`/`.sgf` positions, click **Analyze w/ gnubg** if GNU Backgammon is installed locally.
   - Choose a framing (`contrast` compares the best play against a human blunder; `single_best` asks why one play is best), assign a `train` / `dev` / `test` split, add archetype tags and 2–4 binary **Gold Key Concepts**, and click **Bookmark to Eval Set**.

![1. Import & Picker with real .xg match blunders and SVG board preview](assets/screenshots/01-import-picker.png)

---

## 3. Step 2 — Manage Prompt Versions (`Prompts`)

Open the **Prompts** tab to inspect or refine the wording sent to models:

- Every prompt has 5 editable text sections (`system_prompt`, `task_single`, `task_contrast`, plus blind `choose_system_prompt` and `task_choose`).
- **Immutable versions:** Editing a prompt saves a brand-new version (`v2`, `v3`, …). Historical runs snapshot the exact prompt they used, so editing or deleting a template never alters past results.
- **Safety guardrails:** Code enforces prompt-mode isolation (`position_only` never leaks equities; `task_choose` cannot reference `{target_move}` or `{contrast_move}`).

![Prompts Library with immutable versions and 5-field editor](assets/screenshots/02-prompts-library.png)

---

## 4. Step 3 — Run Your Experiment Matrix (`2. Experiment Runner`)

1. **Connect providers:**
   - **Local Apple Silicon (oMLX):** Enter your oMLX URL (`http://127.0.0.1:8000/v1` for oMLX+Splash+DFlash2+Qwen4, overriding the `:8080/v1` fallback default) and optional API key, click **Discover**, and add a loaded model (e.g., `Qwen4-35B-A3B-4bit`, `$0` local cost).
   - **Cloud APIs:** Add keys in `backend/.env` or the Provider Config panel (Anthropic, OpenAI, Gemini, OpenRouter).
2. **Pick your evaluation task:**
   - **Explain the engine's play:** Grades how accurately and clearly the model explains the target play (and why it beats the contrast blunder).
   - **Find the move (blind):** Hides all candidate moves and equities; the model outputs `MOVE: <play>` and is scored automatically by engine equity loss and blunder rate.
3. **Choose matrix dimensions:** Select **Models**, **Prompt Modes** (`position_only` vs. `engine_grounded`), **Board Representations** (`structured_points`, `structured_xgid`, `ascii_board`, `before_after_diff`, `vision_png`), optional **Prompt Versions**, **Max Tokens**, and **Samples / position** (`1`, `3`, `5`, `10`).
4. **Or import external system traces (`NeonDojo` → `NeonJudge`):** Use the **External System Traces (NeonDojo → NeonJudge)** card on the left to click **Export Inputs (.json)** (`GET /api/benchmarks/{id}/export-inputs`), generate traces in `NeonDojo` using its production prompt pipeline, and click **Import Traces (.json)** (`POST /api/experiments/import-traces`). Imported runs appear in **Experiment Runs** with an **`imported`** badge and go through all 9 deterministic code checks automatically.
5. Click **Run Experiment(s)**. Runs execute asynchronously in the background with live progress bars, automatic retries, **Cancel**, and **Resume**.
6. In **Start Blinded Open Coding Session**, check the **Runs to review** list (completed runs are ticked by default), then click **Launch Blinded Trace Review →** to create a blinded session (`per_position` or `strict_blind`). Until you finalize it, the **Experiment Runs** table shows `hidden` (hover for why) instead of pass and error counts for the runs in that session, because those counts would tell you which model wrote an errored or code-check-failed response.

![2. Experiment Runner with oMLX/Anthropic providers, Prompt Versions picker, and completed runs](assets/screenshots/03-experiment-runner.png)

---

## 5. Step 4 — Blinded Open Coding Review (`3. Open Coding Review`)

Grade responses without brand bias — model identities are stripped server-side and shuffled independently per position (`Response A`, `Response B`, …). See [Expert Review & Axial Coding](review-guide.md) for full details.

**Recommended grading loop per trace (takes ~15–30 seconds):**

1. **Read formatted Markdown or Raw `.md` & scan hover chips:** Responses default to **Rendered** Markdown (headings, lists, bold/italic, inline code, tables) with all move (`8/5*`, `bar/22`) and point (`5-point`, `bar point`) hover chips preserved — switch the header toggle to **Raw `.md`** at any time to inspect exact raw Markdown syntax. Hover any chip to preview it on the sticky SVG board; **red chips** flag illegal moves or ghost checkers immediately.
2. **Press `P` (PASS) or `F` (FAIL):** Use strict binary verdicts (no 1–5 scales).
3. **Press `E` to journal the first/primary failure:** Write a short, concrete note (e.g., *"Flipped pip lead — said 19 behind when 19 ahead"*). Check **Non-model / prompt issue** if the prompt itself was missing context.
4. **Optional:** Highlight exact offending text spans to attach structured evidence tags, tick binary Gold Key Concepts, and press `R` to rank responses and reveal identities (in `per_position` mode).

![3. Open Coding Review with live SVG cross-highlighting on a hallucinated checker](assets/screenshots/04-open-coding-review.png)

| Shortcut | Action |
| :--- | :--- |
| `P` / `F` | Mark active response **PASS** or **FAIL** |
| `N` / `→` / `←` | Next / previous blinded response |
| `E` | Focus the Open Coding journal input |
| `B` / `A` / `V` | Toggle **Before** / **After** board / trajectory arrows |
| `O` | Flip Home Board (**Right** ↔ **Left**) |
| `R` | Open Per-Position Ranking & Reveal modal |

---

## 6. Step 5 — Axial Coding Taxonomy (`4. Axial Coding Studio`)

After open-coding 20–30+ traces:

1. Click **Suggest Clusters from Notes** to group recurring failure themes from your journals.
2. Create or refine emergent **Failure Modes** (`Blocker` vs. `Tolerable`), such as `PERSPECTIVE_CONFUSION`, `PIP_RACE_FLIP`, `BOARD_HALLUC`, or `SCORE_BLIND`.
3. Tag traces with the discovered failure modes so the Analytics dashboard separates hard blockers from tolerable coaching imperfections.

![4. Axial Coding Studio with Suggested Clusters and Emergent Failure Modes](assets/screenshots/05-axial-coding.png)

---

## 7. Step 6 — Pass-All Leaderboard, LLM-as-Judge & Reports (`5. Pass-All & TPR/TNR`)

Finalize your blind session (required before per-model metrics and exports unlock) to inspect:

- **Pass-All Leaderboard:** Compares models on **Human Pass %**, **Blocker Pass-All %**, **Full Pass-All %**, and **Code-Eval Pass %** — every rate includes a **95% confidence interval** so you can tell real improvements from small-sample noise.
- **Blind Move Selection Table:** For `choose_move` runs, compares Best Play %, mean equity loss, blunder rate (`≥ 0.080`), and illegal/missing rates.
- **Ablation Panels:** Side-by-side comparisons across Prompt Modes, Board Representations, Prompt Versions, and Archetypes.
- **Binary LLM-as-Judge Lab:** Run a binary PASS/FAIL judge calibrated strictly on `train` examples and inspect **Judge TPR/TNR**, **Combined (Code + Judge) TPR/TNR**, and **FP/FN Disagreements** on held-out `dev`/`test` splits.
- **Exports:** Download the **Narrative Error Analysis Report (`.md`)**, full **JSON bundle**, or **CSV** (including open-coding notes and latest judge verdicts) to share findings or archive benchmarks.

![5. Pass-All Analytics Leaderboard, Failure Pareto, and Code-Eval TPR/TNR](assets/screenshots/06-analytics-leaderboard.png)

![Binary LLM-as-Judge Lab with Train-Only Few-Shot calibration and FP/FN Disagreements](assets/screenshots/07-llm-judge-lab.png)
