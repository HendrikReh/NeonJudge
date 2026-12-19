"""Experiment matrix orchestrator dispatching models × prompt_modes × board_reps."""

from __future__ import annotations

import json
from typing import List

from sqlalchemy.orm import Session

from ..config import settings
from ..db.models import BenchmarkItem, ExperimentRun, LLMResponse
from ..db.schemas import ExperimentLaunchRequest, ModelSpec
from ..engine.board import BoardState
from ..evals.code_checks import run_code_checks
from ..prompts.templates import build_checkerplay_prompt
from .base import LLMCallResult
from .hyperscalers import call_anthropic, call_gemini
from .mock_provider import call_mock_model
from .omlx import call_openai_compatible


async def _invoke_provider(
    model: ModelSpec,
    system_prompt: str,
    user_prompt: str,
    image_path: str | None,
    board: BoardState,
    dice: tuple[int, int],
    target_move: str,
    contrast_move: str | None,
    away_player: int,
    away_opp: int,
    prompt_mode: str,
    board_rep: str,
) -> LLMCallResult:
    prov = model.provider.lower()
    if prov == "mock":
        return await call_mock_model(
            model_id=model.model_id,
            board=board,
            dice=dice,
            target_move=target_move,
            contrast_move=contrast_move,
            away_player=away_player,
            away_opp=away_opp,
            prompt_mode=prompt_mode,
            board_rep=board_rep,
        )
    if prov == "omlx":
        return await call_openai_compatible(
            base_url=settings.omlx_base_url,
            api_key=settings.omlx_api_key,
            provider="omlx",
            model_id=model.model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=model.temperature,
            max_tokens=model.max_tokens,
            enable_thinking=model.enable_thinking,
        )
    if prov == "openai":
        return await call_openai_compatible(
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            provider="openai",
            model_id=model.model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=model.temperature,
            max_tokens=model.max_tokens,
        )
    if prov == "openrouter":
        return await call_openai_compatible(
            base_url="https://openrouter.ai/api/v1",
            api_key=settings.openrouter_api_key,
            provider="openrouter",
            model_id=model.model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=model.temperature,
            max_tokens=model.max_tokens,
        )
    if prov == "anthropic":
        return await call_anthropic(
            api_key=settings.anthropic_api_key,
            model_id=model.model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=model.temperature,
            max_tokens=model.max_tokens,
        )
    if prov == "gemini":
        return await call_gemini(
            api_key=settings.gemini_api_key,
            model_id=model.model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_path=image_path,
            temperature=model.temperature,
            max_tokens=model.max_tokens,
        )
    return LLMCallResult(response_text="", error_message=f"Unsupported provider: {model.provider}")


async def execute_experiment_matrix(db: Session, req: ExperimentLaunchRequest) -> List[ExperimentRun]:
    items = (
        db.query(BenchmarkItem)
        .filter(BenchmarkItem.benchmark_id == req.benchmark_id)
        .order_by(BenchmarkItem.id.asc())
        .all()
    )
    created_runs: List[ExperimentRun] = []

    for model in req.models:
        for prompt_mode in req.prompt_modes:
            for board_rep in req.board_reps:
                run = ExperimentRun(
                    benchmark_id=req.benchmark_id,
                    model_provider=model.provider,
                    model_id=model.model_id,
                    prompt_mode=prompt_mode,
                    board_rep=board_rep,
                    framing_mode=req.framing_mode or "item_default",
                    params_json=json.dumps(
                        {
                            "temperature": model.temperature,
                            "max_tokens": model.max_tokens,
                            "enable_thinking": model.enable_thinking,
                        }
                    ),
                    status="running",
                )
                db.add(run)
                db.flush()

                had_error = False
                for item in items:
                    pos = item.position
                    board = BoardState.from_dict(json.loads(pos.board_json))
                    d_parts = [int(x) for x in pos.dice.split("-") if x.isdigit()]
                    dice = (d_parts[0], d_parts[1]) if len(d_parts) == 2 else (0, 0)
                    candidates = json.loads(pos.candidates_json or "[]")
                    target_move = item.target_move or pos.best_move or pos.recorded_move
                    contrast_move = item.contrast_move
                    if not contrast_move and len(candidates) >= 2:
                        alt = next((c["move"] for c in candidates if c["move"] != target_move), None)
                        contrast_move = alt
                    framing = req.framing_mode or item.framing_mode

                    rendered = build_checkerplay_prompt(
                        board=board,
                        xgid=pos.xgid,
                        dice=dice,
                        match_length=pos.match_length,
                        away_player=pos.away_player,
                        away_opp=pos.away_opp,
                        crawford=pos.crawford,
                        cube_value=pos.cube_value,
                        cube_owner=pos.cube_owner,
                        target_move=target_move,
                        contrast_move=contrast_move,
                        candidates=candidates,
                        prompt_mode=prompt_mode,
                        board_rep=board_rep,
                        framing_mode=framing,
                    )

                    result = await _invoke_provider(
                        model=model,
                        system_prompt=rendered.system_prompt,
                        user_prompt=rendered.user_prompt,
                        image_path=rendered.image_path,
                        board=board,
                        dice=dice,
                        target_move=target_move,
                        contrast_move=contrast_move,
                        away_player=pos.away_player,
                        away_opp=pos.away_opp,
                        prompt_mode=prompt_mode,
                        board_rep=board_rep,
                    )
                    if result.error_message:
                        had_error = True

                    code_eval = run_code_checks(
                        board=board,
                        dice=dice,
                        target_move=target_move,
                        response_text=result.response_text,
                    )

                    db.add(
                        LLMResponse(
                            run_id=run.id,
                            benchmark_item_id=item.id,
                            rendered_prompt_text=rendered.full_text,
                            rendered_image_path=rendered.image_path,
                            response_text=result.response_text,
                            thinking_trace=result.thinking_trace,
                            code_eval_passed=bool(code_eval["passed"]) and not bool(result.error_message),
                            code_eval_json=json.dumps(code_eval),
                            latency_ms=result.latency_ms,
                            tokens_per_sec=result.tokens_per_sec,
                            input_tokens=result.input_tokens,
                            output_tokens=result.output_tokens,
                            thinking_tokens=result.thinking_tokens,
                            cost_usd=result.cost_usd,
                            error_message=result.error_message,
                        )
                    )

                run.status = "completed_with_errors" if had_error else "completed"
                db.commit()
                db.refresh(run)
                created_runs.append(run)

    return created_runs
