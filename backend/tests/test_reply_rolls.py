"""Small independent boards, with counts derived from open faces and legal turns."""

import pytest

from app.engine.board import BoardState
from app.evals.code_checks import run_code_checks
from app.evals.reply_rolls import reply_counts

ENTRY = "CODE_BAR_ENTRY_OK"
HIT = "CODE_HIT_ROLLS_OK"
DANCE = "CODE_DANCE_ROLLS_OK"


def home(bar=1):
    return BoardState.from_point_maps({p: 2 for p in range(1, 7)}, {23: 2}, opp_bar=bar)


def checks(text, *, target="6/off 6/1", other="6/off 5/off", bar=1):
    result = run_code_checks(home(bar), (6, 5), target, text, other)
    return {c["id"]: c for c in result["checks"]}


def failures(text, **kw):
    return {k for k, v in checks(text, **kw).items() if not v["passed"]}


def test_closed_board_and_double_entry():
    closed = reply_counts(tuple(home(2).points))
    assert (closed.entry, closed.dance, closed.both, closed.hit) == (0, 36, 0, 0)
    # 1 and 4 open. A hit is possible on entering 1, including 1-1.
    board = BoardState.from_point_maps({1: 1, 2: 2, 3: 2, 5: 2, 6: 2}, {23: 2}, opp_bar=2)
    result = reply_counts(tuple(board.points))
    assert (result.entry, result.dance, result.both, result.hit) == (20, 16, 4, 11)


def test_hits_include_indirect_shots_both_orders_and_doubles_once():
    # A single opponent on 1 can reach 4 via a 3, 1-2 or three aces.
    board = BoardState.from_point_maps({4: 1}, {1: 1})
    facts = reply_counts(tuple(board.points))
    assert facts.hit == 11 + 2 + 1
    assert facts.entry is facts.dance is facts.both is None
    # Block the 1-2 order, then also the 2-1 order.
    board.points[2] = 2
    assert reply_counts(tuple(board.points)).hit == 13
    board.points[3] = 2
    assert reply_counts(tuple(board.points)).hit == 11


def test_must_use_larger_die_and_bar_before_hitting():
    # With one on the bar, 1-2 cannot hit on 1 if 3 is blocked and 2 is open.
    board = BoardState.from_point_maps({1: 1, 3: 2, 4: 2, 5: 2, 6: 2}, {}, opp_bar=1)
    assert reply_counts(tuple(board.points)).hit == 9
    # Two checkers on the bar allow 1-2 to enter both.
    board.points[0] = -2
    assert reply_counts(tuple(board.points)).hit == 11


@pytest.mark.parametrize("claim,code", [
    ("The opponent enters on 25 of 36 rolls.", ENTRY),
    ("Opponent can re-enter on **20/36**.", ENTRY),
    ("The opponent dances on 11 rolls out of 36.", DANCE),
    ("It leaves the opponent dancing on 11 of 36 rolls.", DANCE),
    ("The opponent cannot enter on 11/36 rolls.", DANCE),
    ("It gives the opponent 11 hitting rolls out of 36.", HIT),
    ("Their hitting rolls are 11/36.", HIT),
    ("The opponent can hit on 11 of 36 rolls.", HIT),
    ("Der Gegner trifft bei 11 von 36 Würfen.", HIT),
    ("Der Gegner kann bei 25 von 36 Würfen einsetzen.", ENTRY),
    ("Der Gegner tanzt bei 11 von 36 Würfen.", DANCE),
])
def test_numbers_bind_to_event_and_referenced_play(claim, code):
    result = checks("**6/off 6/1**. " + claim)
    assert {k for k, v in result.items() if not v["passed"]} == {code}
    check = result[code]
    assert check["offending_tokens"] and "/36" in check["details"]


def test_swapped_plays_and_repeated_claims():
    assert not failures(
        "After 6/off 6/1, the opponent enters on 11/36 and dances on 25/36. "
        "After 6/off 5/off, the opponent has 20 hitting rolls out of 36 and dances on 16/36."
    )
    assert failures(
        "After 6/off 6/1, the opponent enters on 20/36 and dances on 16/36. "
        "After 6/off 5/off, the opponent enters on 20/36."
    ) == {ENTRY, DANCE}
    assert failures("6/off 6/1. They dance on 11/36. They dance on 25/36.") == {DANCE}


def test_multiple_bar_and_multiple_hit_events_are_distinct():
    assert not failures("6/off 6/1. They enter both on 1/36 and enter on 11/36.", bar=2)
    assert failures("6/off 6/1. They enter both on 11/36.", bar=2) == {ENTRY}
    # Both 5 and 6 are blots. Only 5-6 can hit BOTH from the bar.
    assert not failures("6/off 5/off. They hit both on 2/36 and hit on 20/36.", target="6/off 5/off", other=None, bar=2)
    assert failures("6/off 5/off. They hit both on 20/36.", target="6/off 5/off", other=None, bar=2) == {HIT}


@pytest.mark.parametrize("statement", [
    "You hit on 20 of 36 rolls next turn.",
    "If the opponent could enter on 36/36, this would be risky.",
    "The opponent wins on 25/36 rolls.",
    "The opponent can hit the blot on the 5-point on 11/36.",
    "The opponent can hit on 11/36 rolls from the bar alone.",
    "The opponent does not hit on 11/36 rolls.",
    "The opponent dances on 25/36, not 11/36.",
    "The opponent can enter on about 12/36 rolls.",
    "The opponent can hit on 2/6 rolls.",
])
def test_abstain_on_ambiguous_or_unrelated_numbers(statement):
    assert not failures("6/off 6/1. " + statement)


def test_no_count_checks_on_missing_or_illegal_play():
    for target in (None, "6/off 5/off 8/7", "6/off", "9/4 9/3"):
        result = checks("The opponent dances on 33/36 rolls.", target=target, other=None)
        assert all(result[k]["passed"] for k in (ENTRY, HIT, DANCE))


def test_no_false_bar_event_if_opponent_is_not_on_bar():
    assert not failures("6/off 6/1. The opponent enters on 9 of 36 rolls.", bar=0)


def test_one_turn_can_supply_valid_and_invalid_counts():
    text = "6/off 6/1. The opponent can enter on 11 of 36 rolls but dances on 11 of 36 rolls."
    assert failures(text) == {DANCE}


def test_following_move_belongs_to_the_comparison_not_the_first_number():
    assert not failures(
        "6/off 6/1. The opponent dances on 25 of 36 rolls, compared with 16 after 6/off 5/off."
    )
    assert not failures(
        "6/off 6/1 leaves no shot, whereas 6/off 5/off gives the opponent 20 hitting rolls out of 36."
    )
    assert not failures("6/off 6/1 leaves no shot, whereas the other play gives the opponent 20 hitting rolls out of 36.")


def test_playing_both_dice_can_rule_out_an_apparent_hit():
    board = BoardState.from_point_maps({1: 1, 6: 2, 9: 2}, {4: 1}, opp_bar=1)
    # Entering on 1* strands the 5, but bar/5 4/5 uses both dice.
    assert reply_counts(tuple(board.points)).hit == 9
    board.points[9] = 0
    assert reply_counts(tuple(board.points)).hit == 11


def test_barrier_outside_home_does_not_block_entry():
    assert failures("6/off 6/1. The 12-point blocks the opponent's bar entry.") == {ENTRY}
    assert failures("6/off 6/1. The 10–11 prime hinders re-entry.") == {ENTRY}
    assert not failures("6/off 6/1. The 10–11 prime blocks escape after entry.")
    assert not failures("6/off 6/1. The 5-point blocks re-entry.")
    assert not failures("6/off 6/1. The 12-point does not block bar entry.")


def test_open_faces_with_three_on_bar_still_allow_two_entries():
    board = home(3)
    board.points[1] = 0
    board.points[2] = 0
    assert reply_counts(tuple(board.points)).both == 4


def test_unrecognized_prose_is_not_reported_as_verified():
    result = checks("6/off 6/1 keeps a strong home board.")
    assert all(result[k]["details"].startswith("No unambiguous") for k in (ENTRY, HIT, DANCE))


@pytest.mark.parametrize("event,code", [
    ("They are blocked on the bar on 16/36 rolls.", DANCE),
    ("They stay on the bar on 16 of 36 rolls.", DANCE),
    ("They have 16/36 rolls that hit the 5-point blot.", None),
    ("The opponent has 25/36 rolls that hit the blot.", None),
    ("The opponent cannot hit on 11/36.", None),
    ("The opponent’s shots against you are 20/36.", HIT),
    ("You face 20/36 opponent shots.", HIT),
    ("Only 5 of 36 rolls allow entry.", ENTRY),
    ("The prime (10-12) that contains two checkers and blocks bar entry is useful.", ENTRY),
    ("The prime (4-7) that contains two checkers and blocks bar entry is useful.", None),
])
def test_roll_language(event, code):
    assert failures("6/off 6/1. " + event, other=None) == ({code} if code else set())


def test_roll_counts_match_independent_enumeration_of_all_ordered_dice():
    from itertools import product

    from app.engine.moves import generate_legal_moves

    for n in range(7):
        board = BoardState.from_point_maps({i: 2 for i in range(1, n + 1)}, {16: 2}, opp_bar=2)
        reply = board.swap_sides()
        totals = [
            max(reply.you_bar - end.you_bar for _, end in generate_legal_moves(reply, dice))
            for dice in product(range(1, 7), repeat=2)
        ]
        counts = reply_counts(tuple(board.points))
        assert counts.entry == sum(n > 0 for n in totals)
        assert counts.dance == totals.count(0)
        assert counts.both == totals.count(2)


def test_unrelated_negation_in_prefix_does_not_hide_claim():
    assert failures(
        "6/off 6/1. Consider the risk, not the race: the opponent has 19 hitting rolls out of 36."
    ) == {HIT}
    assert not failures("6/off 6/1. The opponent does not have 19 hitting rolls out of 36.")


@pytest.mark.parametrize("statement", [
    "While 6/off 6/1 leaves no blots (compared to two with 6/off 5/off), the opponent has 0 hitting rolls out of 36.",
    "They can hit on 0 of 36 rolls, fewer than after 6/off 5/off.",
    "It gives the opponent 0 hitting rolls out of 36, a reduction from the 20 out of 36 after 6/off 5/off.",
])
def test_comparison_does_not_transfer_another_plays_count(statement):
    assert checks(statement)[HIT]["passed"]
    assert HIT in failures(statement.replace(" 0 ", " 19 "))


def test_comparison_does_not_hide_explicitly_swapped_counts():
    assert HIT in failures(
        "6/off 6/1 leaves a gap (compared to two with 6/off 5/off) and gives the opponent 20 hitting rolls out of 36."
    )
    assert HIT in failures("They can hit on 0 of 36 rolls after 6/off 5/off.")


def test_pip_investment_is_not_a_pip_total():
    board = BoardState.from_point_maps({15: 4, 6: 3}, {21: 4})
    def agrees(claim):
        summary = run_code_checks(board, (5, 5), "15/10(4)", f"15/10(4). {claim}")
        return next(c["passed"] for c in summary["checks"] if c["id"] == "CODE_PIP_MATH_OK")

    assert agrees("Investing 20 pips into the outfield.")
    assert not agrees("Investing 21 pips into the outfield.")
    assert not agrees("You have 20 pips left.")
