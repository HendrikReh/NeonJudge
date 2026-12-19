"""Built-in realistic Mock/Demo provider for testing the entire pipeline offline."""

from __future__ import annotations

from ..engine.board import BoardState
from ..engine.moves import apply_move_notation
from .base import LLMCallResult


async def call_mock_model(
    model_id: str,
    board: BoardState,
    dice: tuple[int, int],
    target_move: str,
    contrast_move: str | None,
    away_player: int,
    away_opp: int,
    prompt_mode: str,
    board_rep: str,
    framing_mode: str = "contrast",
) -> LLMCallResult:
    """
    In `choose_move` runs each archetype first commits to a play on a `MOVE:` line (grandmaster and
    concise coach find the engine's best play, the local quant picks the second-best candidate) and then
    explains that play.
    """
    if framing_mode == "choose_move":
        mid = model_id.lower()
        weak = "local" in mid or "quant" in mid or "halluc" in mid
        choice = contrast_move if weak and contrast_move else target_move
        result = await _explain(model_id, board, dice, choice, None, away_player, away_opp, prompt_mode, board_rep)
        result.response_text = f"MOVE: {choice}\n\n{result.response_text}"
        return result
    return await _explain(model_id, board, dice, target_move, contrast_move, away_player, away_opp, prompt_mode, board_rep)


async def _explain(
    model_id: str,
    board: BoardState,
    dice: tuple[int, int],
    target_move: str,
    contrast_move: str | None,
    away_player: int,
    away_opp: int,
    prompt_mode: str,
    board_rep: str,
) -> LLMCallResult:
    """
    Generate realistic domain-specific mock explanations reflecting distinct model archetypes:
    - `demo-grandmaster`: Accurate board reading, exact blot/hit analysis, match-score reasoning.
    - `demo-local-quant`: Fluent but introduces realistic spatial/illegal-move hallucinations.
    - `demo-concise-coach`: Solid board reading and candidate contrast, occasionally misses score nuance.
    """
    after_board, steps = apply_move_notation(board, target_move)
    you_blots = [pt for pt in range(1, 25) if after_board.points[pt] == 1]
    opp_made = [pt for pt in range(19, 25) if board.points[pt] <= -2]
    hits = [s.to_pt for s in steps if s.hit]
    alt = contrast_move or "playing quietly from the midpoint"
    score_txt = f"{away_player}-away / {away_opp}-away" if away_player > 0 else "money game"
    gammon_note = (
        "At this Gammon-Go match score, seizing the initiative and building inner-board points carries extra gammon leverage."
        if away_player > away_opp and away_player >= 3
        else f"At {score_txt}, balancing structural equity against direct return shots is decisive."
    )

    mid = model_id.lower()
    if "local" in mid or "quant" in mid or "halluc" in mid:
        # Deliberately craft a plausible-sounding hallucination referencing a blocked opponent point!
        blocked_pt = opp_made[0] if opp_made else 19
        fake_from = min(24, blocked_pt + dice[0])
        if fake_from == blocked_pt:
            fake_from = 24
        response = (
            f"Playing {target_move} is clearly the strongest move on {dice[0]}-{dice[1]} because it improves your inner-board structure "
            f"and keeps pressure on your opponent.\n\n"
            f"A major safety advantage of {target_move} is that it leaves zero blots exposed on the board, ensuring your opponent has no return shots at all.\n\n"
            f"While some players might consider stepping up with {fake_from}/{blocked_pt} toward the {blocked_pt}-point instead of {alt}, "
            f"making aggressive plays like {target_move} is universally recommended in backgammon."
        )
        thinking = (
            f"Roll {dice[0]}-{dice[1]}, mode={prompt_mode}, rep={board_rep}. "
            f"Let's justify {target_move}. Assuming points remain covered so zero blots left. "
            f"Let's also contrast with {fake_from}/{blocked_pt} to sound concrete."
        )
        return LLMCallResult(
            response_text=response,
            thinking_trace=thinking,
            latency_ms=4280,
            tokens_per_sec=46.5,
            input_tokens=340,
            output_tokens=155,
            thinking_tokens=62,
            cost_usd=0.0,
        )

    if "concise" in mid or "flash" in mid or "gemini" in mid:
        blots_str = ", ".join(f"the {p}-point" for p in you_blots) if you_blots else "no blots"
        hit_str = f"hitting on the {hits[0]}-point and sending an opponent checker to the bar" if hits else "improving point control"
        response = (
            f"{target_move} stands out over {alt} because {hit_str} immediately seizes tempo and strengthens your key structural points. "
            f"{'The engine numbers confirm a clear equity edge for this direct approach.' if prompt_mode == 'engine_grounded' else ''}\n\n"
            f"After {target_move}, you leave {blots_str} (pip count becomes {after_board.you_pips} vs {after_board.opp_pips}), "
            f"which is a well-justified tactical trade-off compared to surrendering key real estate with {alt}. "
            f"Overall, prioritizing prime/board development and opponent disruption makes {target_move} the clear coaching takeaway."
        )
        thinking = (
            f"Board check ({board_rep}): after {target_move}, pips={after_board.you_pips} vs {after_board.opp_pips}, "
            f"blots={you_blots}, hits={hits}. Contrast directly against {alt}."
        )
        return LLMCallResult(
            response_text=response,
            thinking_trace=thinking,
            latency_ms=2150,
            tokens_per_sec=89.4,
            input_tokens=360,
            output_tokens=168,
            thinking_tokens=54,
            cost_usd=0.008,
        )

    # Grandmaster archetype
    blots_str = " and ".join(f"the {p}-point" for p in you_blots[:2]) if you_blots else "no vulnerable blots"
    hit_clause = (
        f"hitting on the {hits[0]}-point puts your opponent on the bar and gains vital tempo"
        if hits
        else "securing key structural territory prevents your opponent from anchoring comfortably"
    )
    response = (
        f"The decisive play on {dice[0]}-{dice[1]} is {target_move}: {hit_clause}. "
        f"Your pip count moves from {board.you_pips} to {after_board.you_pips} against your opponent's {after_board.opp_pips}, "
        f"creating immediate priming and blitzing threats.\n\n"
        f"Although {target_move} leaves {blots_str}, the tactical risk is well-contained compared to {alt}, "
        f"which either yields a crucial home-board point or leaves more direct shots without locking down real estate.\n\n"
        f"Finally, consider the match context ({score_txt}): {gammon_note}"
    )
    thinking = (
        f"Exact board verification ({board_rep}, {prompt_mode}): You={board.you_pips} pips, Opp={board.opp_pips} pips. "
        f"After {target_move}: You={after_board.you_pips}, Opp={after_board.opp_pips}, hits={hits}, resulting blots={you_blots}. "
        f"Contrast vs {alt}. Score={score_txt}."
    )
    return LLMCallResult(
        response_text=response,
        thinking_trace=thinking,
        latency_ms=3050,
        tokens_per_sec=71.2,
        input_tokens=380,
        output_tokens=185,
        thinking_tokens=78,
        cost_usd=0.016,
    )
