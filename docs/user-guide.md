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

# Terminal 2 — Frontend Studio (http://localhost:5173)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. (Use `localhost`: on some Macs the frontend does not answer on `127.0.0.1`.) If you just want to try the full workflow in 60 seconds without configuring any model API key, click **Load demo workspace** on the empty **Positions** page (or under **Help**).

The six pages in the top bar follow the workflow from left to right. Pick the **Eval set** and **Review session** in the bar below it; the choice is kept in the address, so a reload or a bookmark brings you back to the same place.

!!! tip "Port configuration"
    NeonJudge defaults to backend port `8001` so it will not collide with a local oMLX server on `8000` (while `backend/app/config.py`'s fallback `OMLX_BASE_URL` is `http://127.0.0.1:8080/v1`, override `OMLX_BASE_URL=http://127.0.0.1:8000/v1` in `backend/.env` or on the **Experiments** page for `:8000` oMLX setups). Override backend/frontend ports via `BACKEND_PORT` in `backend/.env` and `VITE_BACKEND_PORT` (or `VITE_API_TARGET`) when running Vite.

### Stop, restart and update

**Stop:** Press `Ctrl+C` in each of the two terminals. Your matches, grades and results stay in `backend/data/neonjudge.db`. Three things do not survive stopping the backend:

- Experiment runs in progress stop. They show as **Interrupted** after the next start, and **Resume run** generates only the missing responses.
- LLM judge runs in progress are lost, because they are saved only when complete. Start them again.
- API keys and server addresses entered on the **Experiments** page are forgotten. Put them in `backend/.env` to keep them.

**Start again:** The installation steps are not needed a second time.

```bash
# Terminal 1 — Backend
cd backend
source .venv/bin/activate
python -m app.main

# Terminal 2 — Frontend
cd frontend
npm run dev
```

**Update:** Stop both servers and read the upgrade notes in the [changelog](https://github.com/HendrikReh/NeonJudge/blob/main/CHANGELOG.md). To keep a backup, copy the `backend/data/` folder. Then run this from the `NeonJudge` folder and start both servers again:

```bash
git pull
backend/.venv/bin/pip install -e "backend[dev]"
npm --prefix frontend install
```

The backend adds new database columns by itself when it starts. To see which version is running, open `http://127.0.0.1:8001/docs`; the number is next to the title.

---

## 2. Step 1 — Import Matches & Curate an Eval Set (`1 Positions`)

You have three ways to populate positions:

1. **Built-in sample sets (recommended starting point):** click **Sample sets…** and load one. The dialog shows which sets you already have.
   - **Real tournament blunders (Real XG Blunders v2):** 18 authentic 13-point tournament checkerplay blunders from real eXtreme Gammon `.xg` matches, balanced across `6 train / 6 dev / 6 test` covering Crawford, Cubed, Bar Entry, Bear-off, Doubles/Blitz, and Midgame Contact.
   - **Mixed game phases (Stratified v1):** 18 GNU Backgammon 2-ply positions (`6 train / 6 dev / 6 test`) spanning Opening, Blitz, Prime, Holding, Bear-off, Gammon-Go, Gammon-Save, Crawford, and DMP.
2. **Your own matches:** Click **Import match** and choose a `.xg`, `.sgf`, `.mat`, or `.bgf` file (see [Match Formats & gnubg](formats.md)).
3. **Filter and add positions:**
   - Enable **Hide forced moves**, **Contact only**, and set **Error of at least** (e.g., `0.05` equity loss) to isolate instructive positions.
   - For unanalyzed `.mat`/`.sgf` positions, click **Analyze position** if GNU Backgammon is installed locally.
   - Under **Add to eval set**, choose the question for the model (`contrast` compares the best play against a human blunder; `single_best` asks why one play is best) and a `train` / `dev` / `test` split. Position types and 2–4 pass/fail **Key concepts** are optional.

![Positions page with real .xg match blunders and the board preview](assets/screenshots/01-import-picker.png)

---

## 3. Step 2 — Manage Prompt Versions (`2 Prompts`)

Open the **Prompts** page to inspect or refine the wording sent to models:

- Every prompt has 5 editable text sections (`system_prompt`, `task_single`, `task_contrast`, plus blind `choose_system_prompt` and `task_choose`).
- **Immutable versions:** Editing a prompt saves a brand-new version (`v2`, `v3`, …). Historical runs snapshot the exact prompt they used, so editing or deleting a template never alters past results.
- **Safety guardrails:** Code enforces prompt-mode isolation (`position_only` never leaks equities; `task_choose` cannot reference `{target_move}` or `{contrast_move}`).

![Prompts page with saved versions and the editor](assets/screenshots/02-prompts-library.png)

---

## 4. Step 3 — Run Your Experiment Matrix (`3 Experiments`)

1. **Connect models** under **Model connections**:
   - **Local Apple Silicon (oMLX):** Enter your oMLX URL (`http://127.0.0.1:8000/v1` for oMLX+Splash+DFlash2+Qwen4, overriding the `:8080/v1` fallback default) and optional API key, click **Find local models**, and add a loaded model (e.g., `Qwen4-35B-A3B-4bit`, `$0` local cost).
   - **Cloud APIs:** Add keys in `backend/.env` or under **Add or change API keys** (Anthropic, OpenAI, Gemini, OpenRouter).
2. **Pick the task:**
   - **Explain the best play:** Grades how accurately and clearly the model explains the target play (and why it beats the contrast blunder).
   - **Find the best play:** Hides all candidate moves and equities; the model outputs `MOVE: <play>` and is scored automatically by engine equity loss and blunder rate.
3. **Choose what to compare:** **Models**, **What the model sees** (`position_only` vs. `engine_grounded`), **Board format** (`structured_points`, `structured_xgid`, `ascii_board`, `before_after_diff`, `vision_png`), and optional **Prompt version**. **Max tokens**, **Thinking** and **Samples per position** are under **Advanced** (`1`, `3`, `5`, `10`).
4. **Or import external system traces (`NeonDojo` → `NeonJudge`):** On the **Responses from another app** card, click **Export positions (.json)** (`GET /api/benchmarks/{id}/export-inputs`), generate traces in `NeonDojo` using its production prompt pipeline, and click **Import responses (.json)** (`POST /api/experiments/import-traces`). Imported runs appear under **Runs** with an **`imported`** badge and go through all 9 deterministic code checks automatically.
5. Click **Start N runs**. The line next to the button shows how many responses that is and an estimated cost from your earlier runs; paid APIs ask for confirmation first. Runs execute asynchronously in the background with live progress bars, automatic retries, **Cancel**, and **Resume**.
6. In the **Runs** table, tick the runs you want to grade (or **Tick all completed**), then click **Start blind review** to create a blinded session (`per_position` or `strict_blind`). Until you finalize it, the table shows `Hidden while blind` instead of pass and error counts for the runs in that session, because those counts would tell you which model wrote an errored or code-check-failed response.

![Experiments page with the new-run form, model connections and the import card](assets/screenshots/03-experiment-runner.png)

---

## 5. Step 4 — Blinded Open Coding Review (`4 Review`)

Grade responses without brand bias — model identities are stripped server-side and shuffled independently per position (`Response A`, `Response B`, …). See [Expert Review & Axial Coding](review-guide.md) for full details.

**Recommended grading loop per trace (takes ~15–30 seconds):**

1. **Read formatted Markdown or Raw `.md` & scan hover chips:** Responses default to **Rendered** Markdown (headings, lists, bold/italic, inline code, tables) with all move (`8/5*`, `bar/22`) and point (`5-point`, `bar point`) hover chips preserved — switch to **Raw .md** under **Sort, filter and text format** at any time to inspect exact raw Markdown syntax. Hover any chip to preview it on the sticky SVG board; **red chips** flag illegal moves or ghost checkers immediately.
2. **Press `P` (PASS) or `F` (FAIL):** Use strict binary verdicts (no 1–5 scales).
3. **Press `E` to note the first/primary failure:** Write a short, concrete note (e.g., *"Flipped pip lead — said 19 behind when 19 ahead"*). Tick **Not the model's fault** if the prompt itself was missing context.
4. **Optional:** Highlight exact offending text spans to attach structured evidence tags, tag failure modes, tick key concepts, and press `R` to rank responses and reveal identities (in `per_position` mode).
5. **Press `U`** to jump to the next ungraded response, in any position.

![Review page: hovering a red move chip shows the hallucinated checker on the board](assets/screenshots/04-open-coding-review.png)

| Shortcut | Action |
| :--- | :--- |
| `P` / `F` | Mark active response **PASS** or **FAIL** (again to clear) |
| `U` | Next ungraded response, in any position |
| `N` / `→` / `←` | Next / previous blinded response |
| `J` / `K` | Next / previous position |
| `E` | Write a note (`Esc` to leave it) |
| `B` / `A` / `V` | Toggle **Before** / **After** board / trajectory arrows |
| `O` | Flip Home Board (**Right** ↔ **Left**) |
| `R` | Rank and reveal |
| `?` | Help, with all shortcuts |

---

## 6. Step 5 — Axial Coding Taxonomy (`5 Failure modes`)

After open-coding 20–30+ traces:

1. Click **Suggest from my notes** to group recurring failure themes. Nothing changes until you accept a suggestion.
2. Create or refine emergent **Failure Modes** (`Blocker` vs. `Tolerable`), such as `PERSPECTIVE_CONFUSION`, `PIP_RACE_FLIP`, `BOARD_HALLUC`, or `SCORE_BLIND`.
3. Tag traces with the discovered failure modes so the Results page separates hard blockers from tolerable coaching imperfections.

![Failure modes page with counts per failure mode and the tagged review notes](assets/screenshots/05-axial-coding.png)

---

## 7. Step 6 — Pass-All Leaderboard, LLM-as-Judge & Reports (`6 Results`)

Finalize your blind session (required before per-model metrics and exports unlock) to inspect:

- **Overview:** Compares configurations on **Blocker pass-all**, **Full pass-all**, **Your pass rate**, and **Code checks passed** — every rate includes a **95% confidence interval** so you can tell real improvements from small-sample noise.
  For `choose_move` runs, a second table compares Best Play %, mean equity loss, blunder rate (`≥ 0.080`), and illegal/missing rates.
- **What goes wrong:** The failure modes you tagged and the code checks that failed, most frequent first.
- **Prompts, boards, position types:** The same rates per prompt mode, board format, prompt version and position type.
- **Evaluators and judges:** See how well the code checks agree with you. Run a binary PASS/FAIL judge calibrated strictly on `train` examples and inspect **Judge TPR/TNR**, **Combined (Code + Judge) TPR/TNR**, and the responses where you and the judge disagree on held-out `dev`/`test` splits.
- **Exports:** Download the narrative error analysis (**Export report (.md)**), the full **JSON** bundle, or **CSV** (including open-coding notes and latest judge verdicts) to share findings or archive benchmarks.

![Results overview comparing configurations with 95% confidence intervals](assets/screenshots/06-analytics-leaderboard.png)

![LLM judge with TPR/TNR and the responses where it disagrees with the expert](assets/screenshots/07-llm-judge-lab.png)
