# Backgammon LLM Checkerplay Evaluator — Design & Architecture Specification (Hamel Evals FAQ Aligned)

> [!NOTE]
> Aligned end-to-end with Hamel Husain & Shreya Shankar's [AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/): **Error Analysis first (Open Coding → Axial Coding)**, **Binary Pass/Fail & Pass-All metrics** (no Likert 1–5 scales), **deterministic code-based checks before LLM judges**, a **minimal domain-native trace reviewer** for a single domain expert ("benevolent dictator"), and **TPR/TNR validation** on Train/Dev/Test splits.

---

## 1. Core Methodology & Product Principles

1. **Error Analysis Drives Everything (No Premature Rubrics):**
   - Do **not** lock a rigid scoring rubric before looking at traces. Start in **Open Coding Mode**, where the backgammon expert ("benevolent dictator") journals free-text observations on at least **30+ blinded traces**—recording the **first/primary failure** observed as well as non-model/prompt/input issues (*criteria drift* is expected and welcomed).
   - Move to **Axial Coding** to cluster open-ended notes into a crisp, emergent **Failure Taxonomy** (with `Blocker` vs. `Tolerable` severity) and count exact failure frequencies.
2. **Binary Pass/Fail & Pass-All Rates (No 1–5 Likert Scales):**
   - Likert scales blur 3 vs. 4, hide uncertainty in middle values, and produce performative composite scores.
   - Every trace receives a forced binary verdict (**PASS / FAIL**). Gradual progress is tracked through concrete **binary sub-checks** (deterministic code assertions, emergent taxonomy failure flags, and per-position binary Key Concept checks) aggregated into **Blocker Pass-All %** and **Full Pass-All %** with instant drilldown to every individual check.
3. **Code-Based Evaluators First, Validated with TPR / TNR:**
   - Every objective backgammon rule failure is checked deterministically in Python (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`, `CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`, `CODE_BAR_ENTRY_OK`, `CODE_HIT_ROLLS_OK`, `CODE_DANCE_ROLLS_OK`) at zero cost.
   - These code checks immediately **prioritize problematic traces** in the review queue and are validated against the expert's human labels via **True Positive Rate (TPR)** (recall on failures) and **True Negative Rate (TNR)** (specificity on passes) across `train` / `dev` / `test` splits.
4. **Separate Board Perception from Coaching & Keep Brand Bias Out:**
   - Vary **Prompt Mode** (`Position-Only` vs. `Engine-Grounded`) and **Board Representation** (`structured_points`, `structured_xgid`, `ascii_board`, `before_after_diff`, `vision_png`) as controlled axes across **local oMLX (Apple Silicon)** and hyperscaler models.
   - Blind model identities per position (`Response A`, `B`, …) with configurable unblinding (`Reveal Per Position` vs. `Strict Blind`).

---

## 2. End-to-End Evaluation Loop

```mermaid
flowchart LR
    A["1. Match Import<br/>(.xg, .sgf, .mat, .bgf)"] --> B["2. Curated Eval Set<br/>(Non-forced + Optional gnubg)"]
    B --> C["3. Matrix Runner +<br/>Code-Based Evals"]
    C --> D["4. Stage 1: Open Coding<br/>(Pass/Fail + Free-Text Journal)"]
    D --> E["5. Stage 2: Axial Coding<br/>(Cluster Notes → Failure Taxonomy)"]
    E --> F["6. Pass-All Drilldown,<br/>TPR/TNR & Narrative Report"]
    F -. "Fix prompts / models & re-run" .-> C
```

---

## 3. Match Ingestion, Normalization & Curated Eval Sets

| Format | Source | Native Engine Data | Ingestion Strategy |
| :--- | :--- | :--- | :--- |
| `.xg` | eXtreme Gammon | Embedded ply/rollout candidates | Binary `RGMH`/zlib `SaveRecord` parser (+ JSON export fallback) |
| `.sgf` | GNU Backgammon | Optional `A[...]` analysis nodes | SGF game-tree parser + embedded candidate extraction |
| `.mat` | Jellyfish Text | None (moves & scores) | Ply-by-ply state-machine replay; `analysis_source: none` |
| `.bgf` | BGBlitz | Optional XML `<candidate>` evals | Gzip/zlib XML parser + plain-text fallback |

- **Optional Local `gnubg -t` Adapter:** Auto-analyzes unanalyzed `.mat`/`.sgf`/`.bgf` positions on demand when `Engine-Grounded` mode or reference equities are wanted.
- **Curated Move Picker:** Filters out forced plays (`legal_move_count <= 1`), lets the expert filter by blunder size / close equity gap / contact vs. race, pick **Framing Mode** (`single_best` vs. `contrast`), attach **Archetype Tags**, and optionally assign **Dataset Splits** (`train` / `dev` / `test`) and **Binary Key Concepts**.

---

## 4. Deterministic Code-Based Evaluators (Zero-Cost First Line)

Run automatically on every generated or externally imported LLM response immediately before saving:
1. **`CODE_NON_EMPTY`**: Verifies the response emits visible answer text (fails when reasoning models exhaust `max_tokens` inside hidden thinking).
2. **`CODE_NO_ILLEGAL_MOVE`**: Extracts every move notation (`24/21`, `8/5*`, `bar/22`, `6/off`) from the explanation and validates it against the canonical board & dice roll. Flags blocked destinations, backwards moves, bar-entry violations, or impossible dice sums (while exempting opponent-perspective and hypothetical-roll clauses).
3. **`CODE_NO_GHOST_CHECKER`**: Flags moves referencing a starting point where the player on roll has 0 checkers.
4. **`CODE_TARGET_MENTIONED`**: Verifies the explanation actually references the target checkerplay being explained (token-level match).
5. **`CODE_PIP_MATH_OK`**: When the LLM explicitly states a pip count (e.g., `"160 pips"` or `"pip count of 155"`), verifies it matches canonical before/after pip counts for player or opponent.
6. **`CODE_PIP_DIRECTION_OK`**: Flags `PIP_RACE_FLIP` inversions (claiming ahead when strictly behind both before and after the move, or vice versa, with opponent-subject and conditional guards).
7. **`CODE_BAR_ENTRY_OK`** checks explicit opponent entry counts and claims about points blocking entry.
8. **`CODE_HIT_ROLLS_OK`** counts legal replies with a hit, distinguishing single and double hits.
9. **`CODE_DANCE_ROLLS_OK`** checks the number of rolls on which no checker can enter from the bar.

These checks serve two Hamel-recommended goals simultaneously:
- **Deterministic pass/fail gates** (part of `Pass-All` metrics)
- **Smart trace triage**: Sort the review queue by **"Failed Code Checks First"** so the expert spots high-signal failures immediately while keeping random sampling available for discovering unknown failure modes.

---

## 5. Minimal Domain-Native Trace Review Interface

Following Hamel's **"What makes a good custom interface for reviewing LLM outputs?"** guidelines:

- **Render Traces Intelligently for Backgammon:**
  - Sticky left **Interactive SVG Backgammon Board** (Home Left/Right flip, `Before` / `After` / `Arrows`, live pip counts & diff, match score / cube HUD, one-click XGID copy, clickable Engine Candidate preview table).
  - **Board–Text Cross-Highlighting:** Hovering any move or point in the LLM prose illuminates it on the board—and pulses **red** on illegal moves or ghost checkers detected by the deterministic validator.
  - **Collapsible Technical Details:** Exact rendered prompt payload (text/ASCII/PNG), automated code-check breakdown, and hidden thinking/reasoning trace stay collapsed by default so the expert focuses cleanly on the user-facing coaching outcome. Failed code checks are the exception: they are shown above the response.
- **Frictionless Open Coding & Binary Labeling:**
  - Prominent **PASS (`P`)** / **FAIL (`F`)** toggle buttons + progress bar (`"12 of 36 graded"`).
  - **Open-Coding Journal Box (`E`):** Fast free-text field prompting the expert to note the **first/primary failure** observed (and any non-model issues like missing prompt context or unclear board formatting), plus the optional **Not the model's fault** flag and **Inline Span Highlighting** (select any phrase to tag exact evidence).
  - **Emergent Taxonomy Checkboxes:** Once categories are created in Axial Coding, they appear as fast binary toggles (`Blocker` vs. `Tolerable`).
  - **Optional Binary Key Concepts Checklist:** Check off each binary concept covered (`3/4 covered`) when the position defines expected concepts.
- **Navigation, Filtering & Layouts:**
  - Switchable **One** (default, lowest cognitive load), **Side by side**, and **All** views, plus a position strip with grading status.
  - Failed code checks come first by default; filter to ungraded responses or search responses and notes.
  - Keyboard-first flow: `P` Pass, `F` Fail, `U` Next ungraded, `N` / `→` Next, `←` Prev, `J` / `K` Next / previous position, `E` Write a note, `B`/`A` Before/After board, `V` Arrows, `O` Flip Home, `R` Rank & Reveal, `?` Help.

---

## 6. Failure Modes (Axial Coding, Emergent Failure Taxonomy)

A dedicated workspace turning raw Open Coding journals into structured failure modes:
1. View all **unclustered open-coding notes** and inline span highlights side by side with trace snippets.
2. Create, edit, merge, and classify **Failure Modes** (`code`, `name`, `definition`, `severity: blocker | tolerable`).
3. **One-Click Assisted Clustering:** Propose groupings of open notes into candidate failure modes (using keyword/heuristic clustering locally, or optionally an LLM pass) — the expert always **accepts, edits, or rejects** every suggestion to stay in full control of the criteria.
4. Assign taxonomy tags back to traces in one click and view live **failure-mode frequency counts** to see when you reach **theoretical saturation**.

---

## 7. Pass-All Analytics, TPR/TNR Validation & Narrative Export

Instead of opaque composite Likert scores:
1. **Pass-All Leaderboard:**
   - **Human Pass Rate (%)**
   - **Blocker Pass-All Rate (%)** (passes human verdict + all deterministic code checks + zero `Blocker` failure modes)
   - **Full Pass-All Rate (%)** (zero failures of any severity)
   - **Code-Check Pass Rate (%)**, **Binary Key Concepts Hit (%)**, **Speed (`tok/s`) & Cost (`$`)**
   - Instant drilldown from Pass-All to every individual check & failure mode count!
2. **Failure Mode Pareto & Matrix (Models × Failure Modes & Models × Archetypes):**
   - Exact count & % of each discovered failure mode per model, prompt mode (`Position-Only` vs `Engine-Grounded`), and board representation (`structured_points` vs `structured_xgid` vs `ascii_board` vs `before_after_diff` vs `vision_png`).
3. **Automated Evaluator Validation (TPR / TNR):**
   - Evaluates how well deterministic code checks (and future LLM judges) match the expert's binary `FAIL` (positive = error present) vs `PASS` (negative) labels, split by `train` / `dev` / `test`:
     - **TPR (Recall on Failures)** = `TP / (TP + FN)`
     - **TNR (Specificity on Passes)** = `TN / (TN + FP)`
     - Lists exact **False Negatives** and **False Positives** so you can inspect disagreements directly!
4. **Narrative Error Analysis Report Export (Markdown + JSON + CSV):**
   - Generates a shareable, Hamel-style narrative report summarizing top discovered failure modes, exact frequency counts, concrete failure examples from your open-coding notes, representation ablations, and recommended next fixes.
