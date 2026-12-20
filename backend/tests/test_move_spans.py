"""Review-page hover spans come from the same classifier as the code checks (NeonJudge-xn1.7)."""

import json
import os
from pathlib import Path

from app.engine.board import BoardState
from app.evals.code_checks import hover_spans, run_code_checks
from tests.test_blinding import _seed


def _golden_board() -> BoardState:
    return BoardState.from_point_maps(
        you={24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        opp={1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
    )


def _flagged_tokens(res: dict) -> set:
    by_id = {c["id"]: c for c in res["checks"]}
    return {e["token"] for cid in ("CODE_NO_ILLEGAL_MOVE", "CODE_NO_GHOST_CHECKER") for e in by_id[cid]["offending_tokens"]}


def test_hover_verdicts_equal_code_check_verdicts():
    b, dice, target = _golden_board(), (3, 2), "8/5* 7/5"
    texts = [
        "Play 8/5* 7/5. Avoid 24/21 and 9/6; 13/11 8/5* is weaker. Odds are 15/36.",
        "Bear off with 6/off? No: 8/5* 7/5 hits. Then 5/3 continues, and he can play 21/17.",
        "With a 6-1 you would play 13/7 8/7, but 8/5*/3 is wrong and 4/6/8/11/13 is just a list.",
    ]
    for text in texts:
        flagged = _flagged_tokens(run_code_checks(b, dice, target, text))
        spans = hover_spans(b, dice, target, text)
        assert {s["label"].split("(")[0] for s in spans if s["type"] == "illegal"} == flagged, text
        for s in spans:
            assert text[s["start"]:s["end"]] == s["label"]
    # Fractions (including markdown-bolded **20/36** and 6/6 home board) and prose point lists are not move tokens.
    labels = [
        s["label"]
        for s in hover_spans(
            b, dice, target, texts[0] + " " + texts[2] + " Odds are **20/36**, **3/4**, and a 6/6 home board."
        )
    ]
    assert "15/36" not in labels and "6/6" not in labels
    assert not any("20/36" in lbl for lbl in labels) and not any(lbl.startswith("4/6/8") for lbl in labels)

    # Markdown-bolded moves with escaped hit markers (**8/5\* 7/5**) stay inside bold delimiters and mark hits.
    bold_text = "Play **8/5\\* 7/5** to make the 5-point."
    bold_spans = hover_spans(b, dice, target, bold_text)
    assert [(s["label"], s["type"], s["hit"]) for s in bold_spans] == [
        ("8/5\\*", "move", True),
        ("7/5", "move", False),
    ]
    for s in bold_spans:
        assert bold_text[s["start"]:s["end"]] == s["label"]


def test_span_offsets_are_utf16_for_javascript():
    b = _golden_board()
    text = "🎲 Roll 3-2 ⇒ play 8/5* 7/5."
    spans = hover_spans(b, (3, 2), "8/5* 7/5", text)
    units = text.encode("utf-16-le")
    for s in spans:
        assert units[2 * s["start"]:2 * s["end"]].decode("utf-16-le") == s["label"]
    assert [s["label"] for s in spans] == ["8/5*", "7/5"]
    assert spans[0]["hit"] is True and spans[0]["type"] == "move"
    # 7/5 lands where 8/5* already hit: only a token marked with * claims the hit.
    assert spans[1]["hit"] is False and "hits" not in spans[1]["reason"]


def test_review_items_carry_move_spans_before_reveal(tmp_path):
    client, sess_id = _seed(tmp_path)
    blocks = client.get(f"/api/reviews/sessions/{sess_id}").json()["items"]
    reviews = [r for blk in blocks for r in blk["reviews"]]
    assert reviews and all("move_spans" in r for r in reviews)
    with_spans = [r for r in reviews if r["move_spans"]]
    assert with_spans, "demo responses mention moves"
    for r in with_spans:
        assert not r["revealed"]
        for s in r["move_spans"]:
            assert r["response_text"][s["start"]:s["end"]] == s["label"]
            assert s["type"] in ("move", "illegal") and s["reason"]


# Shared with the frontend Vitest suite so both sides are tested on the same backend output.
FRONTEND_FIXTURE = Path(__file__).resolve().parents[2] / "frontend/src/components/board/__fixtures__/moveSpans.json"

FIXTURE_CASES = [
    {
        "name": "fractions, point lists and point references",
        "you": {24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        "opp": {1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
        "dice": [3, 2],
        "target": "8/5* 7/5",
        "text": "Play 8/5* 7/5 to make the 5-point; 15/36 rolls hit back. Avoid 9/6 and 24/21. "
        "The midpoint and bar point stay; 4/6/8/11/13 is just a list.",
    },
    {
        "name": "bar entry",
        "you": {13: 5, 8: 3, 6: 5, 24: 1},
        "opp": {1: 2, 12: 5, 17: 3, 19: 5},
        "you_bar": 1,
        "dice": [4, 2],
        "target": "bar/21 13/11",
        "text": "Enter with bar/21, then 13/11. Entering with bar/19 is impossible: he owns that point.",
    },
    {
        "name": "bear-off",
        "you": {6: 3, 5: 3, 4: 3, 3: 3, 2: 3},
        "opp": {19: 5, 20: 5, 21: 5},
        "dice": [6, 5],
        "target": "6/off 5/off",
        "text": "Bear off with 6/off 5/off. 13/7 would move a checker that is not there.",
    },
    {
        "name": "chains and repeats",
        "you": {24: 2, 13: 4, 8: 2, 7: 2, 6: 5},
        "opp": {1: 1, 5: 1, 12: 4, 15: 1, 17: 2, 19: 4, 21: 2},
        "dice": [3, 2],
        "target": "8/5* 7/5",
        "text": "8/5*/3 is a chained alternative, and 6/off is impossible here.",
    },
]


def _fixture_payload() -> list:
    out = []
    for case in FIXTURE_CASES:
        board = BoardState.from_point_maps(you=case["you"], opp=case["opp"], you_bar=case.get("you_bar", 0))
        spans = hover_spans(board, tuple(case["dice"]), case["target"], case["text"])
        out.append({"name": case["name"], "text": case["text"], "move_spans": spans})
    return out


def test_frontend_span_fixture_is_current():
    """Regenerate with: UPDATE_FIXTURES=1 pytest tests/test_move_spans.py"""
    payload = _fixture_payload()
    if os.environ.get("UPDATE_FIXTURES"):
        FRONTEND_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FRONTEND_FIXTURE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(FRONTEND_FIXTURE.read_text()) == payload
