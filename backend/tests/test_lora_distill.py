"""Tests for leak-free MLX LoRA distillation extraction and trace filtering."""

from pathlib import Path

from app.evals.lora_distill import (
    canonical_xgid_and_board_key,
    extract_distill_manifest,
    filter_and_format_mlx_lora,
    is_holdout_position,
    load_holdout_signatures,
    render_mlx_lora_config,
    split_rendered_prompt,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_data"
BM5_JSON = SAMPLE_DIR / "stratified_xg_blunders_v2.json"


def test_extract_distill_manifest_excludes_all_bm5_dev_and_test_positions():
    holdout_xgids, holdout_boards = load_holdout_signatures([BM5_JSON])
    assert len(holdout_xgids) >= 12  # 6 dev + 6 test
    assert len(holdout_boards) >= 12

    xg_files = sorted(SAMPLE_DIR.glob("*.xg"))
    assert len(xg_files) == 9
    manifest = extract_distill_manifest(
        xg_files,
        holdout_xgids,
        holdout_boards,
        min_blunder=0.050,
    )
    assert manifest["schema_version"] == "1.0"
    assert manifest["item_count"] >= 100
    assert manifest["skipped_holdout"] >= 12

    for item in manifest["items"]:
        assert not is_holdout_position(item["xgid"], holdout_xgids, holdout_boards)
        _, bkey = canonical_xgid_and_board_key(item["xgid"])
        assert bkey not in holdout_boards


def test_filter_and_format_mlx_lora_enforces_holdout_code_checks_and_judge_gate():
    holdout_xgids, holdout_boards = load_holdout_signatures([BM5_JSON])
    # Use a real train-only XG position (opening 3-1) plus one dev holdout position.
    dev_xgid = next(iter(holdout_xgids))
    train_xgid = "XGID=-b----E-C---eE---c-e----B-:0:0:1:31:0:0:0:7:10"
    manifest = {
        "schema_version": "1.0",
        "items": [
            {
                "benchmark_item_id": 1,
                "xgid": train_xgid,
                "target_move": "8/5 6/5",
                "contrast_move": "13/10 24/23",
            },
            {
                "benchmark_item_id": 2,
                "xgid": dev_xgid,
                "target_move": "19/16 7/6",
                "contrast_move": "7/4 4/3",
            },
            {
                "benchmark_item_id": 3,
                "xgid": train_xgid,
                "target_move": "8/5 6/5",
                "contrast_move": "13/10 24/23",
            },
        ],
    }
    good_prose = (
        "Playing 8/5 6/5 is clearly superior to 13/10 24/23 on the opening 3-1 roll. "
        "Making your golden 5-point immediately strengthens your home board, starts building a "
        "blocking structure against the opponent's back checkers on the 1-point, and leaves zero "
        "blots exposed to return shots. By contrast, 13/10 24/23 leaves loose blots and gives up "
        "the chance to secure the single most valuable point on the entire board. Both sides start "
        "tied at 167 pips, and after 8/5 6/5 you stand at 163 pips, four pips ahead in the race "
        "with a dominant inner-board anchor point in hand for attacking or priming games ahead."
    )
    bad_prose = (
        "Play 8/5 6/5 rather than 13/10 24/23. You should also consider the illegal move 19/16 "
        "from an empty point while keeping your 199 pips intact across the opening exchange "
        "even though nobody owns that checker on the opening board arrangement at all here "
        "with plenty of extra words to clear the minimum word length threshold easily for this test."
    )
    rendered = "=== SYSTEM (base-v1, facts v1.2) ===\nBase grounding.\n\n=== USER ===\n[CANONICAL_FACTS v1.2]\nExplain."
    traces_payload = {
        "traces": [
            {
                "benchmark_item_id": 1,
                "xgid": train_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": good_prose,
                "error_message": None,
            },
            {
                "benchmark_item_id": 2,
                "xgid": dev_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": good_prose,
                "error_message": None,
            },
            {
                "benchmark_item_id": 3,
                "xgid": train_xgid,
                "sample_index": 0,
                "rendered_prompt_text": rendered,
                "response_text": bad_prose,
                "error_message": None,
            },
        ]
    }
    out = filter_and_format_mlx_lora(
        manifest,
        traces_payload,
        holdout_xgids,
        holdout_boards,
        judge_pass_item_ids={1, 2, 3},
        min_words=40,
    )
    assert out["stats"]["kept"] == 1
    assert out["stats"]["rejected_holdout"] == 1
    assert out["stats"]["rejected_code_checks"] == 1
    rec = out["train"][0]
    assert [m["role"] for m in rec["messages"]] == ["system", "user", "assistant"]
    assert rec["messages"][0]["content"] == "Base grounding."
    assert rec["messages"][1]["content"].startswith("[CANONICAL_FACTS v1.2]")

    sys_p, usr_p = split_rendered_prompt(rendered)
    assert sys_p == "Base grounding." and usr_p.startswith("[CANONICAL_FACTS v1.2]")
    cfg = render_mlx_lora_config()
    assert "mask_prompt: true" in cfg and "fine_tune_type: lora" in cfg
