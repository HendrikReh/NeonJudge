# Expert Review & Axial Coding Guide

The **Open Coding Review** screen is designed so a backgammon expert ("benevolent dictator") can inspect spatial claims and grade traces without friction.

## Interactive SVG Board & Cross-Highlighting

The sticky left column displays the canonical position oriented to the player on roll (`24 → 1`):

- **Before (`B`) / After (`A`) / Arrows (`V`):** Inspect the pre-move board, resulting blots, and numbered trajectory arrows with hit markers (`*`).
- **Home Board Orientation (`O`):** Flip between Home Board **Right** and **Left** to match your playing habit.
- **Clickable Candidate Table:** Click any engine candidate move to immediately preview its resulting board, pip differential, and arrows.
- **Board–Text Cross-Highlighting:** Move notations (`8/5*`, `24/21`, `bar/22`) and point references (`5-point`, `bar point`, `midpoint`) inside every LLM response become interactive hover chips. Hovering illuminates the point/arrow on the live SVG board—and pulses **red** with an explanation banner if the LLM invented a ghost checker or suggested a blocked point. Move verdicts come from the same server-side classifier as the deterministic code checks, so a red chip always matches a failed `CODE_NO_ILLEGAL_MOVE` / `CODE_NO_GHOST_CHECKER`. Moves the sentence gives to the opponent, or plays for a different named roll, are not marked as your errors.

![Open Coding Review with live SVG cross-highlighting on illegal move chip 19/17](assets/screenshots/04-open-coding-review.png)

## Choosing Which Runs to Review

The **Start Blinded Open Coding Session** card in **2. Experiment Runner** lists the runs of the active Eval Set. Completed runs are ticked by default; failed, cancelled, interrupted and still-running runs are not, so their errors and partial results stay out of your review. Tick or untick runs as needed before you click **Launch Blinded Trace Review →**. With every run ticked, the session includes all runs, as before. Through the API, pass the run IDs as `run_ids` to `POST /api/reviews/sessions` (see the [API reference](api-reference.md#creating-a-review-session-post-apireviewssessions)).

## Blindness Protocol

- Model identities (`Response A`, `Response B`, …) are shuffled independently **per position** using a deterministic session seed so identities cannot leak across positions.
- **Server-side enforcement:** Model names, providers, prompt modes, board representations, speed, and cost are stripped from API responses until unlocked.
- **Reveal policies:**
  - `per_position` *(default)*: Unlock identities for a position after rating and ranking its responses.
  - `strict_blind`: Lock all identities (`HTTP 403` on per-position reveal) until the entire session is finalized.
  - **Outside the review page too:** while any blind session is open (either policy), Analytics and LLM-as-Judge results are served model-free (no per-model leaderboard, ablations or archetype matrix; no model, prompt mode or response id in disagreement and verdict rows), and the Narrative/JSON/CSV exports return `HTTP 403`. Finalize the session to see and export everything.

## Switchable Layouts, Markdown Toggle & Keyboard Shortcuts

- **Prose Format (`Rendered` | `Raw .md`):** By default, responses render formatted Markdown (headings, bullet/numbered lists, bold/italic, inline code, tables) while slicing server `move_spans` by character offset so every interactive move/point chip and inline text selection stays exact. Switch to **Raw `.md`** in the header toolbar at any time to inspect the raw monospace Markdown output without losing hover chips.
- **View Layouts:** Switch between **Focus** (single blinded response), **Stack** (all responses vertically), and **2-Up** (side-by-side comparison).

| Key | Action |
| :--- | :--- |
| `P` / `F` | Mark active response **PASS** or **FAIL** |
| `N` / `→` / `←` | Next / previous blinded response |
| `E` | Focus the Open Coding journal input |
| `B` / `A` | Toggle **Before** / **After** board |
| `V` | Toggle checker trajectory arrows |
| `O` | Flip Home Board (**Right** ↔ **Left**) |
| `R` | Open Per-Position Ranking & Reveal modal |

Shortcuts are ignored while Cmd, Ctrl or Alt is held, so browser commands such as Cmd+F never change a verdict.

## Inline Span Annotations & Collapsible Details

Select any phrase inside an LLM explanation to open the floating tagger and save structured span evidence (`Hallucinated Board`, `Illegal Move`, `Wrong Pip/Shot Math`, `Score Blindness`, `Generic Fluff`, `Sharp Insight`, `Clear Coaching`). Technical details (code-check assertions, hidden thinking/reasoning trace, and the exact rendered prompt/PNG) stay collapsed by default so you grade the coaching outcome cleanly.

![Axial Coding Studio showing Suggested Clusters and Emergent Failure Taxonomy](assets/screenshots/05-axial-coding.png)
