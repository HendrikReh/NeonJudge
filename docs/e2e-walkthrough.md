# Complete End-to-End Evaluation Walkthrough

This walkthrough traces a full **NeonJudge** evaluation cycle from raw eXtreme Gammon (`.xg`) tournament matches to a finalized Pass-All leaderboard, calibrated Binary LLM-as-Judge, and Narrative Error Analysis Report — illustrated with real screens from the Studio.

---

## Flow at a Glance

1. **Import & Curate (`1. Import & Picker`):** Ingest `.xg`/`.sgf`/`.mat`/`.bgf` matches, filter for real blunders, and build a leak-free `train` / `dev` / `test` Eval Set.
2. **Version Prompts (`Prompts`):** Iterate on system prompts and task wording as immutable versions (`v1`, `v2`, …) with code-enforced blinding.
3. **Run Controlled Matrix (`2. Experiment Runner`):** Queue background runs across Models (oMLX + Hyperscalers) × Effort × Prompt Versions × Prompt Modes × Board Representations × Samples.
4. **Blinded Open Coding (`3. Open Coding Review`):** Grade shuffled traces (`PASS`/`FAIL`), catch hallucinated moves instantly via live SVG cross-highlighting, and journal the primary failure.
5. **Axial Coding (`4. Axial Coding Studio`):** Cluster Open Coding journals into an emergent `Blocker` vs. `Tolerable` failure taxonomy.
6. **Pass-All Analytics & Code-Eval Validation (`5. Pass-All & TPR/TNR`):** Finalize blinding, inspect **Blocker Pass-All %** and **Full Pass-All %** with 95% confidence intervals, and validate deterministic code checks.
7. **Binary LLM-as-Judge & Close the Loop (`5. Pass-All & TPR/TNR`):** Calibrate a binary judge strictly on `train` examples, audit FP/FN disagreements, graduate repeatable errors into deterministic code checks, and export your report.

---

## Stage 1 — Import Real Matches & Curate an Eval Set

Open **1. Import & Picker** to bring real backgammon positions into NeonJudge:

- Click **Upload Match (`.xg` / `.sgf` / `.mat` / `.bgf`)** to ingest your own match files, **or** click **Load Real XG Blunders v2 (18)** / **Load Stratified v1 (GNUbg)** to seed a balanced 18-position (`6 train / 6 dev / 6 test`) Eval Set in one click.
- Use **Hide forced moves**, **Contact only**, and **Min blunder (`0.05`)** to surface only instructive positions. Here, filtering `golgitok - Schiemann 13pt Backgammon Studio ...xg` (`336` XG-analyzed positions) immediately isolates 23 blunders (`-0.182`, `-0.173`, `-0.142`, …).
- Inspect the live canonical SVG board (`24 → 1`, with numbered trajectory arrows), select a **Question Framing** (`Contrast: Why Best Move beats Alternative` or `Single Best`), assign a `train` / `dev` / `test` split, tag archetypes, and bookmark the position into your Eval Set.

![1. Import & Picker showing real .xg blunders, SVG board arrows, and Bookmark panel](assets/screenshots/01-import-picker.png)

---

## Stage 2 — Version Prompt Hypotheses (`Prompts`)

Before launching an ablation, open the **Prompts** tab to manage your prompt wording cleanly:

- **Default v1** stores the built-in wording on initial startup. Click **+ New Prompt (from Built-in)** or **Fork as New Prompt** to test a new hypothesis (for example, `Pip-First Coach v1` instructing the model to state the canonical pip race before strategy, then refined to `v2` requiring concise bullets and shot counts).
- **Versions are immutable:** Editing `Pip-First Coach v2` saves `Pip-First Coach v3`. Every experiment run snapshots the exact prompt text it executed, so deleting older versions never breaks historical analytics.
- **Guardrails are code-enforced:** Board state, match context, and engine equities are assembled in Python; `task_single` requires `{target_move}`, `task_contrast` requires `{target_move}` and `{contrast_move}`, and blind `task_choose` forbids both placeholders.

![Prompts Library showing grouped Default v1 and Pip-First Coach v1/v2 versions with the 5-field editor](assets/screenshots/02-prompts-library.png)

---

## Stage 3 — Configure & Run the Experiment Matrix

Switch to **2. Experiment Runner** and select your target Eval Set (e.g. `NeonJudge Real XG Blunders Benchmark v2 (18 positions)`):

1. **Connect providers:** Click **Discover** against local Apple Silicon **oMLX** (`$0.000` cost) and/or configure hyperscaler keys (`Anthropic`, `OpenAI`, `Gemini`, `OpenRouter`) in `backend/.env` or the left panel.
2. **Choose Task:**
   - **Explain the engine's play** — tests explanation fidelity (in `position_only` or `engine_grounded` mode).
   - **Find the move (blind)** — hides candidate moves and equities (`position_only` enforced, `before_after_diff` blocked) and scores the model's `MOVE:` line directly by engine equity loss.
3. **Select matrix dimensions:** Check **Prompt Modes**, **Board Representation Axis** (`Structured Point List (No Raw XGID)` is recommended for reasoning models), **Prompt Versions** (e.g. `Default v1` + `Pip-First Coach v2`), **Max Tokens** (`4096` for oMLX thinking caps; `8192` for high-effort adaptive-thinking Claude models), and **Samples / position** (`1`, `3`, `5`, or `10`).
4. Click **Run Experiment(s)**. Runs execute asynchronously in the background with per-provider concurrency limits, automatic transient retries, live progress bars, **Cancel**, and **Resume**.

In the **Experiment Runs** table below, you immediately see deterministic code-eval pass rates, throughput (`tok/s`), and USD cost side-by-side — for example, on Real XG Blunders v2 (`engine_grounded` · `structured_points`), `claude-sonnet-5-5 · effort high` passed `12/18` (`117 tok/s`, `$1.156`), `claude-opus-5-5 · effort medium` passed `11/18` (`$1.336`), `claude-opus-5-5 · effort high` passed `7/18` (`$2.065`), and local `Qwen4-35B-A3B-4bit` passed `6/18` (`123.6 tok/s`, `$0.000`).

5. Click **Launch Blinded Trace Review →** to create a shuffled blinded review session (`per_position` or `strict_blind`).

![2. Experiment Runner showing oMLX/Anthropic providers, Prompt Versions picker, and completed Claude 5.5 vs Qwen4 runs](assets/screenshots/03-experiment-runner.png)

---

## Stage 4 — Blinded Open Coding Review

Open **3. Open Coding Review**. While a blind session is open, model identities, providers, prompt modes, thinking traces, and speed/cost are stripped server-side so you grade purely on coaching quality:

- **Sort by `Code-Eval Failed First`** to surface broken traces immediately.
- **Hover any move chip (`13/10`, `24/21`, `19/17`)** to inspect it directly on the sticky SVG board. In the screenshot below, hovering the red chip `19/17` draws a red dashed ghost arrow (`✕`) on the board and raises **`ILLEGAL MOVE (19/17): No checker on the 19-point (hallucinated checker).`** — driven by the exact same server-side classifier as `CODE_NO_ILLEGAL_MOVE` / `CODE_NO_GHOST_CHECKER`.
- **Click any row in the Candidate Moves table** to preview its resulting board, toggle **Before (`B`) / After (`A`) / Arrows (`V`) / Home (`O`)**, and tick the binary **Gold Key Concepts** checklist.
- **Grade rapidly with the keyboard:** Press **`P`** (PASS) or **`F`** (FAIL), press **`E`** to write your concise Open Coding journal note describing the *first/primary failure*, highlight offending prose spans to attach structured evidence tags, and press **`R`** to rank responses and reveal identities once ready.

![3. Open Coding Review showing live SVG board cross-highlighting on red illegal move chip 19/17 with Candidate Moves and Binary Sub-Checks](assets/screenshots/04-open-coding-review.png)

---

## Stage 5 — Axial Coding Studio (Emergent Failure Taxonomy)

After open-coding 20–30+ traces, switch to **4. Axial Coding Studio** to turn free-text journals into a crisp, measurable failure taxonomy:

1. Click **Suggest Clusters from Notes** to propose candidate failure categories grouped from your Open Coding journals.
2. Review each proposal in **Proposed Clusters (Human-in-the-Loop Review)** and click **Accept & Tag** or **Reject**.
3. Refine your **Emergent Failure Modes** on the left, marking each as either:
   - **`blocker`** — unacceptable coaching errors (`ILLEGAL_MOVE`, `BOARD_HALLUC`, `PIP_RACE_FLIP`, `PERSPECTIVE_CONFUSION`) that fail **Blocker Pass-All %**, or
   - **`tolerable`** — minor omissions (`SCORE_BLIND`) tracked separately in **Full Pass-All %**.
4. Toggle tags directly on **Open Coding Journals & Trace Tagging** on the right until your unclustered failure count reaches zero.

![4. Axial Coding Studio showing Suggested Clusters, Emergent Failure Modes (Blocker vs Tolerable), and Open Coding Journal tagging](assets/screenshots/05-axial-coding.png)

---

## Stage 6 — Pass-All Leaderboard, 95% CIs & Code-Eval Validation

Once your review pass is complete, finalize the blind session (unlocking per-model analytics and exports) and open **5. Pass-All & TPR/TNR**:

- **Pass-All Leaderboard (Binary Outcomes):** Compares each `(model_label, prompt_label, prompt_mode, board_rep, framing_mode)` configuration on **Human Pass %**, **Blocker Pass-All %**, **Full Pass-All %**, **Code Evals %**, **Concepts Hit %**, and **Speed / Cost per 100**. Every pass rate displays a **95% Wilson/Kish confidence interval** in brackets (e.g., `57.1% [25–84.2]` vs. `20% [3.6–62.4]`) so small-sample uncertainty stays visible.
- **Emergent Failure Mode Pareto & Code-Check Drilldown:** Pinpoints which exact failure modes (`Suggests illegal or blocked move`, `Reverses pip-race lead/deficit`, …) and which deterministic checks (`CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_PIP_DIRECTION_OK`) drive failures.
- **Automated Evaluator Validation (TPR & TNR):** Filter across `ALL`, `TRAIN`, `DEV`, and `TEST` splits to measure **TPR** (failure recall) and **TNR** (pass specificity) of deterministic code checks against your human verdicts, plus **False Negatives** (candidates for an LLM judge) and **False Positives** (code rules to refine).

![5. Pass-All Analytics showing Pass-All Leaderboard with 95% CIs, Failure Pareto, Code-Check Drilldown, and TPR/TNR Validation](assets/screenshots/06-analytics-leaderboard.png)

---

## Stage 7 — Binary LLM-as-Judge Lab & Closing the Eval Loop

Scroll down on **5. Pass-All & TPR/TNR** to the **Binary LLM-as-Judge Lab — TPR & TNR Validation (Train-Only Few-Shot)** panel:

1. Select a **Target Failure Mode** (or `Overall Coaching Quality`), pick a **Judge Provider** & **Model ID** (e.g., local `omlx: Qwen4-35B-A3B-4bit` at `$0.0000` or a cloud judge), set **Train Few-Shot** (e.g., `4` balanced FAIL/PASS examples drawn **strictly from `train`**), choose target splits (`train` + `dev`, keeping `test` held out), and refine the strictly binary JSON rubric prompt.
2. Click **Run Binary Judge**. Every judge prompt is grounded in the canonical point-by-point board state, pips, match score, Gold Key Concepts, and code-check output.
3. Inspect **Judge TPR / TNR**, **Combined (Code + Judge) TPR / TNR**, and **Judge vs. Human Disagreements**:
   - In the real run below, inspecting the 5 `FP` disagreements revealed genuine semantic bugs that had slipped past early code checks — including `PIP_RACE_FLIP` (*"claims 'you are 7 pips behind' when canonical pips are 145 vs 152 (7 pips AHEAD)"* and *"claims 'you're 19 pips behind' when canonical pips are 168 vs 187"*).
   - That disagreement audit directly motivated graduating pip-race direction flips into the zero-cost deterministic check **`CODE_PIP_DIRECTION_OK`**, which immediately caught 5 more `PIP_RACE_FLIP` errors on Real XG Blunders v2!
4. Finally, click **Export Narrative Report (`.md`)**, **JSON Bundle**, or **CSV Traces** at the top right to archive and share your full error-analysis findings (including leaderboard, failure Pareto, code-eval TPR/TNR, LLM-as-Judge validation, disagreements, and representative Open Coding notes).

![Binary LLM-as-Judge Lab showing Train-Only Few-Shot Rubric, Judge & Combined TPR/TNR cards, and FP/FN Disagreements](assets/screenshots/07-llm-judge-lab.png)
