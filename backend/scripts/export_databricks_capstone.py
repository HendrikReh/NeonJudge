#!/usr/bin/env python3
"""Export a sanitized, two-batch NeonJudge snapshot for the Databricks Lakehouse capstone.

Produces:
  <out-dir>/
    manifest.json
    README_DATABRICKS.md
    volumes/
      eval_snapshots/
        batch_01/<table>/<table>_batch_01.jsonl
        batch_02/<table>/<table>_batch_02.jsonl
      xg_matches/*.xg            (left out of anonymized exports by default)
      board_renders/*.png + board_renders_manifest.jsonl

Usage:
  python backend/scripts/export_databricks_capstone.py
  python backend/scripts/export_databricks_capstone.py --out-dir backend/data/databricks_export --catalog workspace
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.engine.board import BoardState  # noqa: E402
from app.engine.render_png import render_board_png  # noqa: E402

DEFAULT_DB = ROOT / "backend" / "data" / "neonjudge.db"
DEFAULT_OUT = ROOT / "backend" / "data" / "databricks_export"
DEFAULT_SAMPLE_DIR = ROOT / "sample_data"

GENERIC_PLAYER_NAMES = {
    "",
    "you",
    "opponent",
    "benchmark",
    "grandmaster",
    "challenger",
    "player 1",
    "player 2",
    "player a",
    "player b",
    "white",
    "black",
    "x",
    "o",
    "on roll",
}

# "<handle> - <handle> 13pt <site> <date>.xg", as the name of a match file or quoted in a note.
_MATCH_FILENAME_RE = re.compile(r"^(.+?) - (.+?) \d+pt\b")
_QUOTED_FILENAME_RE = re.compile(
    r"(\S+) - (\S[^\n]{0,60}?) \d+pt\b[^\n]{0,80}?\.(?:xg|mat|sgf|bgf|txt)\b", re.IGNORECASE
)

# Never redacted: board and model identifiers, where a handle could only match by accident.
UNREDACTED_COLUMNS = {
    "xgid",
    "board_json",
    "model_provider",
    "model_id",
    "model_label",
    "judge_provider",
    "judge_model_id",
}

SENSITIVE_KEY_PATTERNS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "authorization",
    "bearer",
    "access_token",
    "auth_token",
    "api_token",
    "refresh_token",
    "base_url",
    "endpoint",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(pat in lowered for pat in SENSITIVE_KEY_PATTERNS)


def sanitize_json_obj(obj: Any) -> Any:
    """Recursively remove credential/endpoint keys and local filesystem paths."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if _is_sensitive_key(str(k)):
                continue
            cleaned[k] = sanitize_json_obj(v)
        return cleaned
    if isinstance(obj, list):
        return [sanitize_json_obj(item) for item in obj]
    if isinstance(obj, str):
        if obj.startswith("/Users/") or obj.startswith("/Volumes/"):
            return Path(obj).name
        return obj
    return obj


class PlayerAnonymizer:
    """Deterministically maps real player handles to Player_01, Player_02, ..."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._mapping: dict[str, str] = {}

    def alias(self, name: str | None) -> str:
        raw = (name or "").strip()
        if not self.enabled or raw.lower() in GENERIC_PLAYER_NAMES:
            return raw
        key = raw.lower()
        if key not in self._mapping:
            self._mapping[key] = f"Player_{len(self._mapping) + 1:02d}"
        return self._mapping[key]

    def sanitize_filename(self, filename: str, match_id: int, fmt: str) -> str:
        if not self.enabled:
            return filename
        lowered = filename.lower()
        if any(
            marker in lowered
            for marker in ("benchmark", "demo", "stratified", "bundle")
        ):
            return filename
        # Replace real player handles in match filenames like "PlayerA - PlayerB 13pt ... .xg"
        stem = Path(filename).stem
        suffix = Path(filename).suffix or f".{fmt}"
        short_hash = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:8]
        return f"match_{match_id:03d}_{short_hash}{suffix}"

    def learn_filename(self, filename: str) -> None:
        """Register both handles of a match filename."""
        found = _MATCH_FILENAME_RE.match(filename)
        for name in found.groups() if found else ():
            self.alias(name)

    def learn_quoted_filenames(self, text: str | None) -> None:
        """Register the handles of match filenames quoted in free text (their match may be deleted)."""
        for found in _QUOTED_FILENAME_RE.finditer(text or ""):
            for name in found.groups():
                self.alias(name)

    def redact_text(self, text: str) -> str:
        if not self.enabled or not text or not self._mapping:
            return text
        patterns = [
            # Short handles match whole words only, or "Al" would rewrite "also".
            re.escape(name) if len(name) >= 4 else rf"(?<![^\W_]){re.escape(name)}(?![^\W_])"
            for name in sorted(self._mapping, key=len, reverse=True)
        ]
        return re.sub(
            "|".join(patterns),
            lambda m: self._mapping.get(m.group(0).lower(), "Player"),
            text,
            flags=re.IGNORECASE,
        )

    def _redact_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self._redact_value(v) for v in value]
        if isinstance(value, dict):
            return {k: self._redact_value(v) for k, v in value.items()}
        return value

    def redact_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """Redact every text column, so a new column cannot leak names by being forgotten here."""
        if not self.enabled:
            return row
        out = dict(row)
        for column, value in row.items():
            if not isinstance(value, str) or column in UNREDACTED_COLUMNS:
                continue
            # Stored JSON escapes non-ASCII letters, which would hide a handle from a plain text search.
            parsed = _parse_json_safe(value, None) if column.endswith("_json") else None
            if parsed is None:
                out[column] = self.redact_text(value)
            else:
                redacted = self._redact_value(parsed)
                if redacted != parsed:
                    out[column] = json.dumps(redacted, ensure_ascii=False)
        return out


def _parse_json_safe(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _compute_model_label(model_id: str, params: dict[str, Any]) -> str:
    effort = params.get("effort")
    return f"{model_id} · effort {effort}" if effort else model_id


def _compute_prompt_label(params: dict[str, Any]) -> str:
    snap = params.get("prompt")
    if isinstance(snap, dict) and snap.get("name") is not None:
        return f"{snap['name']} v{snap.get('version', 1)}"
    custom = str(params.get("prompt_label") or "").strip()
    return custom or "built-in"


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(rows)


def _fetch_all(conn: sqlite3.Connection, sql: str) -> list[dict[str, Any]]:
    cur = conn.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _render_benchmark_boards(
    positions_by_id: dict[int, dict[str, Any]],
    benchmark_pos_ids: set[int],
    renders_dir: Path,
    catalog: str,
) -> tuple[dict[int, str], list[dict[str, Any]]]:
    """Render 720x500 PNGs for benchmark positions and return position_id -> UC Volume path."""
    renders_dir.mkdir(parents=True, exist_ok=True)
    pos_to_vol_path: dict[int, str] = {}
    manifest_rows: list[dict[str, Any]] = []

    for pos_id in sorted(benchmark_pos_ids):
        pos = positions_by_id.get(pos_id)
        if not pos:
            continue
        board_dict = _parse_json_safe(pos.get("board_json"), None)
        if not isinstance(board_dict, dict):
            continue
        board = BoardState.from_dict(board_dict)
        dice_parts = [int(x) for x in str(pos.get("dice") or "").split("-") if x.isdigit()]
        dice = (dice_parts[0], dice_parts[1]) if len(dice_parts) == 2 else (0, 0)
        match_label = (
            f"{pos.get('away_player', 0)}a-{pos.get('away_opp', 0)}a"
            + (" Crawford" if pos.get("crawford") else "")
            if pos.get("match_length")
            else "Money"
        )
        rendered = render_board_png(
            board=board,
            output_dir=renders_dir,
            dice=dice,
            cube_label=str(pos.get("cube_value") or 1),
            match_label=match_label,
        )
        vol_path = f"/Volumes/{catalog}/neonjudge_raw/board_renders/{rendered.name}"
        pos_to_vol_path[pos_id] = vol_path
        manifest_rows.append(
            {
                "position_id": pos_id,
                "xgid": pos["xgid"],
                "dice": pos["dice"],
                "filename": rendered.name,
                "volume_path": vol_path,
                "size_bytes": rendered.stat().st_size,
            }
        )

    return pos_to_vol_path, manifest_rows


def _build_databricks_readme(
    catalog: str,
    manifest: dict[str, Any],
) -> str:
    b1 = manifest["batches"]["batch_01"]["table_counts"]
    b2 = manifest["batches"]["batch_02"]["table_counts"]
    if manifest["unstructured_assets"]["xg_matches_count"]:
        xg_step = f"Upload `volumes/xg_matches/*.xg` → `/Volumes/{catalog}/neonjudge_raw/xg_matches/`"
        if manifest["anonymize_players"]:
            xg_step += " (these files contain the players' real names)"
    else:
        xg_step = (
            "No `.xg` files are included: they contain the players' real names. "
            "Export with `--copy-sample-xg` to add the public `sample_data/` matches anyway"
        )
    return f"""# NeonJudge Databricks Free Edition Capstone — Upload & Setup Guide

Generated at `{manifest["exported_at"]}` (anonymize_players=`{manifest["anonymize_players"]}`).

## 1. Create Schemas & Unity Catalog Volumes (Run once in Databricks SQL Editor)

Databricks Free Edition gives you the default `{catalog}` catalog with full Unity Catalog Volumes, Lakeflow Declarative Pipelines (DLT), and Lakeflow Jobs support:

```sql
CREATE SCHEMA IF NOT EXISTS {catalog}.neonjudge_raw;
CREATE SCHEMA IF NOT EXISTS {catalog}.neonjudge_bronze;
CREATE SCHEMA IF NOT EXISTS {catalog}.neonjudge_silver;
CREATE SCHEMA IF NOT EXISTS {catalog}.neonjudge_gold;

CREATE VOLUME IF NOT EXISTS {catalog}.neonjudge_raw.eval_snapshots;
CREATE VOLUME IF NOT EXISTS {catalog}.neonjudge_raw.xg_matches;
CREATE VOLUME IF NOT EXISTS {catalog}.neonjudge_raw.board_renders;
```

## 2. Two-Batch Incremental Upload (for Delta Time Travel & Auto Loader)

Upload via **Catalog Explorer → `{catalog}` → `neonjudge_raw` → Volumes → Upload to this volume**:

1. **Unstructured assets (Day 9):**
   - {xg_step}
   - Upload `volumes/board_renders/*` → `/Volumes/{catalog}/neonjudge_raw/board_renders/`
2. **Batch 1 first (Days 3–11 baseline — Version 0):**
   - Upload every entity subfolder inside `volumes/eval_snapshots/batch_01/` into `/Volumes/{catalog}/neonjudge_raw/eval_snapshots/` so the layout becomes:
     - `/Volumes/{catalog}/neonjudge_raw/eval_snapshots/matches/matches_batch_01.jsonl`
     - `/Volumes/{catalog}/neonjudge_raw/eval_snapshots/experiment_runs/experiment_runs_batch_01.jsonl`
     - `/Volumes/{catalog}/neonjudge_raw/eval_snapshots/llm_responses/llm_responses_batch_01.jsonl`
     - *(and the remaining entity folders)*
   - Run your Bronze → Silver → Gold pipeline once to establish **Delta Version 0** (includes Session #6 finalized human ground truth + Judge Run #3 `claude-sonnet-5-5`).
3. **Batch 2 later (Days 4, 11 & 13 incremental demo — Version 1):**
   - Upload the `*_batch_02.jsonl` files from `volumes/eval_snapshots/batch_02/<table>/` into the matching `/Volumes/{catalog}/neonjudge_raw/eval_snapshots/<table>/` folders.
   - Re-run your pipeline: Auto Loader picks up **only** the new `batch_02` files (Gemma 4 & OpenAI `v4+facts-v1.2` sweeps + Judge Run #14 `gpt-6.2-sol` calibration), advancing Delta to **Version 1**.

## 3. Row Counts by Batch

| Table | Batch 1 (`v0`) | Batch 2 (`v1` delta) | Total |
| :--- | ---: | ---: | ---: |
{chr(10).join(f"| `{tbl}` | {b1.get(tbl, 0)} | {b2.get(tbl, 0)} | {b1.get(tbl, 0) + b2.get(tbl, 0)} |" for tbl in sorted(set(b1) | set(b2)))}

## 4. Day-4 Time Travel Quick Check

```sql
DESCRIBE HISTORY {catalog}.neonjudge_gold.gold_lora_teacher_dataset;

-- Teacher traces newly unlocked in Batch 2:
SELECT response_id, model_label, prompt_label, xgid
FROM {catalog}.neonjudge_gold.gold_lora_teacher_dataset VERSION AS OF 1
EXCEPT
SELECT response_id, model_label, prompt_label, xgid
FROM {catalog}.neonjudge_gold.gold_lora_teacher_dataset VERSION AS OF 0;
```

## 5. Day-8 Unity Catalog Blind-Review Governance (Dynamic View)

```sql
CREATE OR REPLACE VIEW {catalog}.neonjudge_gold.v_blind_review_queue AS
SELECT
  r.review_id,
  r.session_id,
  s.status AS session_status,
  r.blind_alias,
  i.xgid,
  i.dataset_split,
  resp.response_text,
  resp.code_eval_passed,
  CASE
    WHEN s.status = 'finalized' OR is_account_group_member('eval_admins') THEN run.model_provider
    ELSE NULL
  END AS model_provider,
  CASE
    WHEN s.status = 'finalized' OR is_account_group_member('eval_admins') THEN run.model_label
    ELSE NULL
  END AS model_label,
  CASE
    WHEN s.status = 'finalized' OR is_account_group_member('eval_admins') THEN resp.cost_usd
    ELSE NULL
  END AS cost_usd,
  CASE
    WHEN s.status = 'finalized' OR is_account_group_member('eval_admins') THEN resp.thinking_trace
    ELSE NULL
  END AS thinking_trace
FROM {catalog}.neonjudge_silver.silver_response_reviews r
JOIN {catalog}.neonjudge_silver.silver_review_sessions s ON r.session_id = s.id
JOIN {catalog}.neonjudge_silver.silver_llm_responses resp ON r.response_id = resp.id
JOIN {catalog}.neonjudge_silver.silver_experiment_runs run ON resp.run_id = run.id
JOIN {catalog}.neonjudge_silver.silver_benchmark_items i ON resp.benchmark_item_id = i.id;
```

## 6. Day-11 Lakeflow Declarative Pipeline Expectations (Spark Schema for `code_eval_json`)

```python
from pyspark.sql import functions as F, types as T

CODE_EVAL_SCHEMA = T.StructType([
    T.StructField("passed", T.BooleanType()),
    T.StructField("failed_count", T.IntegerType()),
    T.StructField("checks", T.ArrayType(T.StructType([
        T.StructField("id", T.StringType()),
        T.StructField("name", T.StringType()),
        T.StructField("passed", T.BooleanType()),
        T.StructField("details", T.StringType()),
        T.StructField("offending_tokens", T.ArrayType(T.StringType())),
    ]))),
])
```

Extract each check into a boolean column in Silver (`CODE_NON_EMPTY`, `CODE_NO_ILLEGAL_MOVE`,
`CODE_NO_GHOST_CHECKER`, `CODE_TARGET_MENTIONED`, `CODE_PIP_MATH_OK`, `CODE_PIP_DIRECTION_OK`)
and attach `@dlt.expect(...)` expectations directly in your Lakeflow pipeline.
"""


def export_databricks_capstone(
    db_path: Path,
    out_dir: Path,
    *,
    catalog: str = "workspace",
    run_cutoff_id: int | None = 44,
    session_cutoff_id: int | None = 13,
    judge_run_cutoff_id: int | None = 10,
    anonymize_players: bool = True,
    render_boards: bool = True,
    copy_sample_xg: bool | None = None,
    sample_dir: Path = DEFAULT_SAMPLE_DIR,
) -> dict[str, Any]:
    if not db_path.exists():
        raise FileNotFoundError(f"NeonJudge SQLite database not found: {db_path}")

    # .xg files carry the players' names inside, so an anonymized export leaves them out unless asked.
    if copy_sample_xg is None:
        copy_sample_xg = not anonymize_players

    exported_at = datetime.now(timezone.utc).isoformat()
    anonymizer = PlayerAnonymizer(enabled=anonymize_players)

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        matches_raw = _fetch_all(conn, "SELECT * FROM matches ORDER BY id")
        positions_raw = _fetch_all(conn, "SELECT * FROM positions ORDER BY id")
        benchmarks_raw = _fetch_all(conn, "SELECT * FROM benchmarks ORDER BY id")
        benchmark_items_raw = _fetch_all(conn, "SELECT * FROM benchmark_items ORDER BY id")
        failure_modes_raw = _fetch_all(conn, "SELECT * FROM failure_modes ORDER BY id")
        runs_raw = _fetch_all(conn, "SELECT * FROM experiment_runs ORDER BY id")
        responses_raw = _fetch_all(conn, "SELECT * FROM llm_responses ORDER BY id")
        sessions_raw = _fetch_all(conn, "SELECT * FROM review_sessions ORDER BY id")
        reviews_raw = _fetch_all(conn, "SELECT * FROM response_reviews ORDER BY id")
        annotations_raw = _fetch_all(conn, "SELECT * FROM inline_annotations ORDER BY id")
        judge_runs_raw = _fetch_all(conn, "SELECT * FROM llm_judge_runs ORDER BY id")
        judge_verdicts_raw = _fetch_all(conn, "SELECT * FROM llm_judge_verdicts ORDER BY id")
    finally:
        conn.close()

    # Learn every handle before any row is written: from matches, positions, filenames and quoted filenames.
    for m in matches_raw:
        anonymizer.alias(m.get("player_a"))
        anonymizer.alias(m.get("player_b"))
        anonymizer.learn_filename(m["filename"])
    for p in positions_raw:
        anonymizer.alias(p.get("player_name"))
    sample_xg_files = sorted(sample_dir.glob("*.xg")) if sample_dir.exists() else []
    for xg_file in sample_xg_files:
        anonymizer.learn_filename(xg_file.name)
    for rows, column in (
        (benchmarks_raw, "description"),
        (benchmark_items_raw, "expert_reference_note"),
        (reviews_raw, "open_coding_note"),
        (annotations_raw, "comment"),
    ):
        for row in rows:
            anonymizer.learn_quoted_filenames(row.get(column))

    # Auto-derive clean cutoffs when running on smaller/synthetic databases
    if runs_raw and (run_cutoff_id is None or max(r["id"] for r in runs_raw) <= run_cutoff_id):
        sorted_run_ids = sorted(r["id"] for r in runs_raw)
        run_cutoff_id = sorted_run_ids[max(0, (len(sorted_run_ids) // 2) - 1)]
    if sessions_raw and (
        session_cutoff_id is None or max(s["id"] for s in sessions_raw) <= session_cutoff_id
    ):
        sorted_sess_ids = sorted(s["id"] for s in sessions_raw)
        session_cutoff_id = sorted_sess_ids[max(0, (len(sorted_sess_ids) // 2) - 1)]
    if judge_runs_raw and (
        judge_run_cutoff_id is None
        or max(j["id"] for j in judge_runs_raw) <= judge_run_cutoff_id
    ):
        sorted_jr_ids = sorted(j["id"] for j in judge_runs_raw)
        judge_run_cutoff_id = sorted_jr_ids[max(0, (len(sorted_jr_ids) // 2) - 1)]

    # Ensure referential integrity: any run referenced by a batch_01 session MUST be in batch_01,
    # and any session referenced by a batch_01 judge_run MUST be in batch_01.
    response_to_run = {r["id"]: r["run_id"] for r in responses_raw}
    batch1_session_ids = {
        s["id"] for s in sessions_raw if session_cutoff_id is not None and s["id"] <= session_cutoff_id
    }
    batch1_judge_run_ids = {
        j["id"]
        for j in judge_runs_raw
        if judge_run_cutoff_id is not None
        and j["id"] <= judge_run_cutoff_id
        and j["session_id"] in batch1_session_ids
    }
    required_run_ids_for_b1 = {
        response_to_run[rev["response_id"]]
        for rev in reviews_raw
        if rev["session_id"] in batch1_session_ids and rev["response_id"] in response_to_run
    }
    batch1_run_ids = {
        r["id"]
        for r in runs_raw
        if (run_cutoff_id is not None and r["id"] <= run_cutoff_id)
        or r["id"] in required_run_ids_for_b1
    }

    # Build fresh output directories
    volumes_dir = out_dir / "volumes"
    snapshots_dir = volumes_dir / "eval_snapshots"
    xg_dir = volumes_dir / "xg_matches"
    renders_dir = volumes_dir / "board_renders"
    if snapshots_dir.exists():
        shutil.rmtree(snapshots_dir)

    # Render PNG boards for benchmark positions (unstructured UC Volume asset)
    positions_by_id = {p["id"]: p for p in positions_raw}
    benchmark_pos_ids = {bi["position_id"] for bi in benchmark_items_raw}
    pos_to_vol_path: dict[int, str] = {}
    render_manifest_rows: list[dict[str, Any]] = []
    if render_boards and benchmark_pos_ids:
        pos_to_vol_path, render_manifest_rows = _render_benchmark_boards(
            positions_by_id, benchmark_pos_ids, renders_dir, catalog
        )
        _write_jsonl(renders_dir / "board_renders_manifest.jsonl", render_manifest_rows)

    # Copy public sample_data/*.xg into xg_matches volume staging dir
    copied_xg_files: list[str] = []
    if copy_sample_xg and sample_xg_files:
        xg_dir.mkdir(parents=True, exist_ok=True)
        for xg_file in sample_xg_files:
            shutil.copy2(xg_file, xg_dir / xg_file.name)
            copied_xg_files.append(xg_file.name)
    elif anonymize_players:
        # Remove the copies an earlier export left here; any other file was not put there by this script.
        for xg_file in sample_xg_files:
            (xg_dir / xg_file.name).unlink(missing_ok=True)
    named_xg_files = len(list(xg_dir.glob("*.xg"))) if anonymize_players else 0
    if named_xg_files:
        print(
            f"warning: {named_xg_files} .xg file(s) in {xg_dir} contain real player names",
            file=sys.stderr,
        )

    # Sanitize & shape dimension tables (all go into batch_01)
    matches_out: list[dict[str, Any]] = []
    for m in matches_raw:
        pa = anonymizer.alias(m.get("player_a"))
        pb = anonymizer.alias(m.get("player_b"))
        raw_meta = sanitize_json_obj(_parse_json_safe(m.get("raw_metadata_json"), {}))
        raw_meta_str = anonymizer.redact_text(json.dumps(raw_meta, ensure_ascii=False))
        matches_out.append(
            {
                "id": m["id"],
                "filename": anonymizer.sanitize_filename(m["filename"], m["id"], m["format"]),
                "format": m["format"],
                "player_a": pa,
                "player_b": pb,
                "match_length": m["match_length"],
                "imported_at": m["imported_at"],
                "raw_metadata_json": raw_meta_str,
                "_export_batch": "batch_01",
                "_exported_at": exported_at,
            }
        )

    positions_out: list[dict[str, Any]] = []
    for p in positions_raw:
        positions_out.append(
            {
                "id": p["id"],
                "match_id": p["match_id"],
                "game_num": p["game_num"],
                "move_num": p["move_num"],
                "player_name": anonymizer.alias(p.get("player_name")),
                "xgid": p["xgid"],
                "board_json": p["board_json"],
                "dice": p["dice"],
                "match_length": p["match_length"],
                "away_player": p["away_player"],
                "away_opp": p["away_opp"],
                "crawford": bool(p["crawford"]),
                "cube_value": p["cube_value"],
                "cube_owner": p["cube_owner"],
                "recorded_move": p["recorded_move"],
                "best_move": p["best_move"],
                "equity_loss": p["equity_loss"],
                "legal_move_count": p["legal_move_count"],
                "candidates_json": p["candidates_json"],
                "analysis_source": p["analysis_source"],
                "board_render_volume_path": pos_to_vol_path.get(p["id"]),
                "_export_batch": "batch_01",
                "_exported_at": exported_at,
            }
        )

    benchmarks_out = [
        {**b, "_export_batch": "batch_01", "_exported_at": exported_at}
        for b in benchmarks_raw
    ]
    benchmark_items_out = [
        {
            **bi,
            "resolved_target": bi["target_move"]
            or positions_by_id.get(bi["position_id"], {}).get("best_move")
            or positions_by_id.get(bi["position_id"], {}).get("recorded_move"),
            "_export_batch": "batch_01",
            "_exported_at": exported_at,
        }
        for bi in benchmark_items_raw
    ]
    failure_modes_out = [
        {**fm, "_export_batch": "batch_01", "_exported_at": exported_at}
        for fm in failure_modes_raw
    ]

    # Partition fact tables into batch_01 vs batch_02
    def split_rows(
        rows: list[dict[str, Any]], is_b1
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        b1, b2 = [], []
        for row in rows:
            if is_b1(row):
                b1.append(row)
            else:
                b2.append(row)
        return b1, b2

    runs_shaped: list[dict[str, Any]] = []
    for run in runs_raw:
        params = sanitize_json_obj(_parse_json_safe(run.get("params_json"), {}))
        batch_name = "batch_01" if run["id"] in batch1_run_ids else "batch_02"
        runs_shaped.append(
            {
                "id": run["id"],
                "benchmark_id": run["benchmark_id"],
                "model_provider": run["model_provider"],
                "model_id": run["model_id"],
                "model_label": _compute_model_label(run["model_id"], params),
                "effort": params.get("effort"),
                "prompt_label": _compute_prompt_label(params),
                "source_app": params.get("source_app") or "neonjudge",
                "imported": bool(params.get("imported", False)),
                "prompt_mode": run["prompt_mode"],
                "board_rep": run["board_rep"],
                "framing_mode": run["framing_mode"],
                "params_json": json.dumps(params, ensure_ascii=False),
                "status": run["status"],
                "created_at": run["created_at"],
                "_export_batch": batch_name,
                "_exported_at": exported_at,
            }
        )

    item_to_pos = {bi["id"]: bi["position_id"] for bi in benchmark_items_raw}
    responses_shaped: list[dict[str, Any]] = []
    for resp in responses_raw:
        batch_name = "batch_01" if resp["run_id"] in batch1_run_ids else "batch_02"
        pos_id = item_to_pos.get(resp["benchmark_item_id"])
        responses_shaped.append(
            {
                "id": resp["id"],
                "run_id": resp["run_id"],
                "benchmark_item_id": resp["benchmark_item_id"],
                "sample_index": resp["sample_index"],
                "rendered_image_volume_path": pos_to_vol_path.get(pos_id) if pos_id else None,
                "response_text": resp["response_text"],
                "thinking_trace": resp["thinking_trace"],
                "has_thinking_trace": bool((resp.get("thinking_trace") or "").strip()),
                "code_eval_passed": bool(resp["code_eval_passed"]),
                "code_eval_json": resp["code_eval_json"],
                "latency_ms": resp["latency_ms"],
                "tokens_per_sec": resp["tokens_per_sec"],
                "input_tokens": resp["input_tokens"],
                "output_tokens": resp["output_tokens"],
                "thinking_tokens": resp["thinking_tokens"],
                "cost_usd": resp["cost_usd"],
                "error_message": resp["error_message"],
                "move_choice_json": resp["move_choice_json"],
                "created_at": resp["created_at"],
                "_export_batch": batch_name,
                "_exported_at": exported_at,
            }
        )

    sessions_shaped = [
        {
            "id": s["id"],
            "benchmark_id": s["benchmark_id"],
            "name": s["name"],
            "blind_mode": bool(s["blind_mode"]),
            "reveal_policy": s["reveal_policy"],
            "seed": s["seed"],
            "revealed_items_json": s["revealed_items_json"],
            "status": s["status"],
            "created_at": s["created_at"],
            "finalized_at": s["finalized_at"],
            "_export_batch": "batch_01" if s["id"] in batch1_session_ids else "batch_02",
            "_exported_at": exported_at,
        }
        for s in sessions_raw
    ]

    reviews_shaped = [
        {
            "id": rev["id"],
            "session_id": rev["session_id"],
            "response_id": rev["response_id"],
            "blind_alias": rev["blind_alias"],
            "verdict": rev["verdict"],
            "open_coding_note": anonymizer.redact_text(rev.get("open_coding_note") or ""),
            "non_model_issue": bool(rev["non_model_issue"]),
            "failure_mode_ids_json": rev["failure_mode_ids_json"],
            "checked_concepts_json": rev["checked_concepts_json"],
            "rank_order": rev["rank_order"],
            "reviewed_at": rev["reviewed_at"],
            "_export_batch": "batch_01" if rev["session_id"] in batch1_session_ids else "batch_02",
            "_exported_at": exported_at,
        }
        for rev in reviews_raw
    ]

    review_to_session = {rev["id"]: rev["session_id"] for rev in reviews_raw}
    annotations_shaped = [
        {
            **ann,
            "_export_batch": (
                "batch_01"
                if review_to_session.get(ann["review_id"]) in batch1_session_ids
                else "batch_02"
            ),
            "_exported_at": exported_at,
        }
        for ann in annotations_raw
    ]

    judge_runs_shaped = [
        {
            "id": jr["id"],
            "session_id": jr["session_id"],
            "benchmark_id": jr["benchmark_id"],
            "failure_mode_id": jr["failure_mode_id"],
            "name": jr["name"],
            "judge_provider": jr["judge_provider"],
            "judge_model_id": jr["judge_model_id"],
            "few_shot_count": jr["few_shot_count"],
            "target_splits_json": jr["target_splits_json"],
            "status": jr["status"],
            "created_at": jr["created_at"],
            "_export_batch": "batch_01" if jr["id"] in batch1_judge_run_ids else "batch_02",
            "_exported_at": exported_at,
        }
        for jr in judge_runs_raw
    ]

    judge_verdicts_shaped = [
        {
            "id": jv["id"],
            "judge_run_id": jv["judge_run_id"],
            "review_id": jv["review_id"],
            "response_id": jv["response_id"],
            "verdict": jv["verdict"],
            "reasoning": jv["reasoning"],
            "latency_ms": jv["latency_ms"],
            "tokens_per_sec": jv["tokens_per_sec"],
            "cost_usd": jv["cost_usd"],
            "error_message": jv["error_message"],
            "created_at": jv["created_at"],
            "_export_batch": "batch_01" if jv["judge_run_id"] in batch1_judge_run_ids else "batch_02",
            "_exported_at": exported_at,
        }
        for jv in judge_verdicts_raw
    ]

    runs_b1, runs_b2 = split_rows(runs_shaped, lambda r: r["_export_batch"] == "batch_01")
    resp_b1, resp_b2 = split_rows(responses_shaped, lambda r: r["_export_batch"] == "batch_01")
    sess_b1, sess_b2 = split_rows(sessions_shaped, lambda r: r["_export_batch"] == "batch_01")
    rev_b1, rev_b2 = split_rows(reviews_shaped, lambda r: r["_export_batch"] == "batch_01")
    ann_b1, ann_b2 = split_rows(annotations_shaped, lambda r: r["_export_batch"] == "batch_01")
    jr_b1, jr_b2 = split_rows(judge_runs_shaped, lambda r: r["_export_batch"] == "batch_01")
    jv_b1, jv_b2 = split_rows(judge_verdicts_shaped, lambda r: r["_export_batch"] == "batch_01")

    # Referential integrity verification for Batch 1 standalone
    b1_resp_ids = {r["id"] for r in resp_b1}
    b1_rev_ids = {r["id"] for r in rev_b1}
    dangling_b1_reviews = [r["id"] for r in rev_b1 if r["response_id"] not in b1_resp_ids]
    dangling_b1_verdicts = [
        v["id"]
        for v in jv_b1
        if v["response_id"] not in b1_resp_ids or v["review_id"] not in b1_rev_ids
    ]
    if dangling_b1_reviews or dangling_b1_verdicts:
        raise RuntimeError(
            f"Referential integrity violation in batch_01: "
            f"reviews={len(dangling_b1_reviews)}, judge_verdicts={len(dangling_b1_verdicts)}"
        )

    batch_tables: dict[str, dict[str, list[dict[str, Any]]]] = {
        "batch_01": {
            "matches": matches_out,
            "positions": positions_out,
            "benchmarks": benchmarks_out,
            "benchmark_items": benchmark_items_out,
            "failure_modes": failure_modes_out,
            "experiment_runs": runs_b1,
            "llm_responses": resp_b1,
            "review_sessions": sess_b1,
            "response_reviews": rev_b1,
            "inline_annotations": ann_b1,
            "llm_judge_runs": jr_b1,
            "llm_judge_verdicts": jv_b1,
        },
        "batch_02": {
            "experiment_runs": runs_b2,
            "llm_responses": resp_b2,
            "review_sessions": sess_b2,
            "response_reviews": rev_b2,
            "inline_annotations": ann_b2,
            "llm_judge_runs": jr_b2,
            "llm_judge_verdicts": jv_b2,
        },
    }

    batch_counts: dict[str, dict[str, int]] = {"batch_01": {}, "batch_02": {}}
    for batch_name, tables in batch_tables.items():
        for table_name, rows in tables.items():
            if not rows:
                batch_counts[batch_name][table_name] = 0
                continue
            target = snapshots_dir / batch_name / table_name / f"{table_name}_{batch_name}.jsonl"
            batch_counts[batch_name][table_name] = _write_jsonl(
                target, [anonymizer.redact_row(row) for row in rows]
            )

    manifest = {
        "schema_version": "1.0-databricks-capstone",
        "exported_at": exported_at,
        "catalog": catalog,
        "anonymize_players": anonymize_players,
        "anonymized_player_count": len(anonymizer._mapping),
        "xg_files_with_player_names": named_xg_files,
        "cutoffs": {
            "run_cutoff_id": run_cutoff_id,
            "session_cutoff_id": session_cutoff_id,
            "judge_run_cutoff_id": judge_run_cutoff_id,
        },
        "batches": {
            "batch_01": {"table_counts": batch_counts["batch_01"]},
            "batch_02": {"table_counts": batch_counts["batch_02"]},
        },
        "unstructured_assets": {
            "xg_matches_count": len(copied_xg_files),
            "board_renders_count": len(render_manifest_rows),
        },
        "referential_integrity": {
            "batch_01_dangling_reviews": len(dangling_b1_reviews),
            "batch_01_dangling_judge_verdicts": len(dangling_b1_verdicts),
            "verified": True,
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "README_DATABRICKS.md").write_text(
        _build_databricks_readme(catalog, manifest), encoding="utf-8"
    )
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export a sanitized two-batch NeonJudge dataset for Databricks Unity Catalog Volumes."
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to neonjudge.db")
    parser.add_argument(
        "--out-dir", type=Path, default=DEFAULT_OUT, help="Output directory (gitignored)"
    )
    parser.add_argument(
        "--catalog",
        default="workspace",
        help="Target Databricks Unity Catalog name (default: workspace for Free Edition)",
    )
    parser.add_argument("--run-cutoff-id", type=int, default=44)
    parser.add_argument("--session-cutoff-id", type=int, default=13)
    parser.add_argument("--judge-run-cutoff-id", type=int, default=10)
    parser.add_argument(
        "--anonymize-players",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Deterministically replace real player handles with Player_01, Player_02, ...",
    )
    parser.add_argument(
        "--render-boards",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Render 720x500 PNGs for benchmark positions into volumes/board_renders/",
    )
    parser.add_argument(
        "--copy-sample-xg",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Copy sample_data/*.xg into volumes/xg_matches/. The files contain real player names, "
        "so the default is on only with --no-anonymize-players",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest = export_databricks_capstone(
        db_path=args.db,
        out_dir=args.out_dir,
        catalog=args.catalog,
        run_cutoff_id=args.run_cutoff_id,
        session_cutoff_id=args.session_cutoff_id,
        judge_run_cutoff_id=args.judge_run_cutoff_id,
        anonymize_players=args.anonymize_players,
        render_boards=args.render_boards,
        copy_sample_xg=args.copy_sample_xg,
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
