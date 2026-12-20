#!/usr/bin/env python3
"""CLI for leak-free MLX LoRA dataset extraction & trace formatting.

Usage:
  1) Extract leak-free teacher inputs from real .xg matches:
     python backend/scripts/lora_distill.py extract \
       --xg-dir sample_data \
       --out /tmp/lora_distill_inputs.json

  2) Generate teacher traces via NeonDojo's exact production prompt pipeline:
     cargo run --locked -p neondojo --bin neonjudge_eval -- \
       --inputs /tmp/lora_distill_inputs.json \
       --prompt-mode engine_grounded \
       --out /tmp/lora_teacher_traces.json

  3) Filter through holdout + 100%-TNR code checks (+ optional judge pass IDs)
     and emit `train.jsonl`, `valid.jsonl`, and `mlx_lora_config.yaml`:
     python backend/scripts/lora_distill.py format \
       --manifest /tmp/lora_distill_inputs.json \
       --traces /tmp/lora_teacher_traces.json \
       --out-dir backend/data/lora_distill
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.evals.lora_distill import (  # noqa: E402
    extract_distill_manifest,
    filter_and_format_mlx_lora,
    load_holdout_signatures,
    render_mlx_lora_config,
)

DEFAULT_BENCHMARKS = [
    ROOT / "sample_data" / "stratified_xg_blunders_v2.json",
    ROOT / "sample_data" / "stratified_checkerplay_benchmark.json",
]


def cmd_extract(args: argparse.Namespace) -> int:
    bench_paths = [Path(p) for p in (args.holdout_benchmark or DEFAULT_BENCHMARKS) if Path(p).exists()]
    holdout_xgids, holdout_boards = load_holdout_signatures(bench_paths)
    xg_dir = Path(args.xg_dir)
    match_paths = sorted(p for p in xg_dir.rglob("*") if p.is_file())
    manifest = extract_distill_manifest(
        match_paths,
        holdout_xgids,
        holdout_boards,
        min_blunder=args.min_blunder,
        max_items=args.max_items,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"Extracted {manifest['item_count']} leak-free position(s) "
        f"(skipped {manifest['skipped_holdout']} holdout overlap(s)) -> {out_path}"
    )
    return 0


def cmd_format(args: argparse.Namespace) -> int:
    bench_paths = [Path(p) for p in (args.holdout_benchmark or DEFAULT_BENCHMARKS) if Path(p).exists()]
    holdout_xgids, holdout_boards = load_holdout_signatures(bench_paths)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    traces = json.loads(Path(args.traces).read_text(encoding="utf-8"))
    judge_ids = None
    if args.judge_pass_ids:
        raw = json.loads(Path(args.judge_pass_ids).read_text(encoding="utf-8"))
        judge_ids = {int(x) for x in raw}

    result = filter_and_format_mlx_lora(
        manifest,
        traces,
        holdout_xgids,
        holdout_boards,
        judge_pass_item_ids=judge_ids,
        min_words=args.min_words,
        max_words=args.max_words,
        valid_ratio=args.valid_ratio,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for split_name in ("train", "valid"):
        path = out_dir / f"{split_name}.jsonl"
        lines = [json.dumps(rec, ensure_ascii=False) for rec in result[split_name]]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    cfg_path = out_dir / "mlx_lora_config.yaml"
    cfg_path.write_text(
        render_mlx_lora_config(model_path=args.model, data_dir=str(out_dir)),
        encoding="utf-8",
    )
    print(f"Stats: {json.dumps(result['stats'])}")
    print(f"Wrote {len(result['train'])} train, {len(result['valid'])} valid, and {cfg_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Leak-free MLX LoRA distillation pipeline for NeonJudge.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract leak-free export-inputs manifest from match files.")
    p_ext.add_argument("--xg-dir", required=True, help="Directory containing .xg/.sgf/.mat/.bgf match files.")
    p_ext.add_argument("--out", required=True, help="Output manifest JSON path.")
    p_ext.add_argument("--min-blunder", type=float, default=0.030)
    p_ext.add_argument("--max-items", type=int, default=None)
    p_ext.add_argument("--holdout-benchmark", action="append", default=None)
    p_ext.set_defaults(func=cmd_extract)

    p_fmt = sub.add_parser("format", help="Filter teacher traces and emit MLX LoRA train/valid JSONL.")
    p_fmt.add_argument("--manifest", required=True)
    p_fmt.add_argument("--traces", required=True)
    p_fmt.add_argument("--out-dir", required=True)
    p_fmt.add_argument("--judge-pass-ids", default=None, help="Optional JSON array of judge-passing benchmark_item_ids.")
    p_fmt.add_argument("--model", default="Qwen4-35B-A3B-4bit")
    p_fmt.add_argument("--min-words", type=int, default=80)
    p_fmt.add_argument("--max-words", type=int, default=380)
    p_fmt.add_argument("--valid-ratio", type=float, default=0.1)
    p_fmt.add_argument("--holdout-benchmark", action="append", default=None)
    p_fmt.set_defaults(func=cmd_format)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
