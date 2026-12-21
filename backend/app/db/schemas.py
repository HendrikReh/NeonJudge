"""Pydantic request/response schemas aligned with Hamel Husain's Evals FAQ."""

from __future__ import annotations

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field

from ..config import settings


class GoldConceptItem(BaseModel):
    id: str
    text: str
    core: bool = True


class BenchmarkCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""


class BenchmarkItemCreate(BaseModel):
    position_id: int
    framing_mode: str = "contrast"  # 'single_best' | 'contrast'
    dataset_split: str = "dev"      # 'train' | 'dev' | 'test'
    target_move: Optional[str] = None
    contrast_move: Optional[str] = None
    archetype_tags: List[str] = Field(default_factory=list)
    gold_checklist: List[GoldConceptItem] = Field(default_factory=list)
    expert_reference_note: str = ""


class BenchmarkItemUpdate(BaseModel):
    framing_mode: Optional[str] = None
    dataset_split: Optional[str] = None
    target_move: Optional[str] = None
    contrast_move: Optional[str] = None
    archetype_tags: Optional[List[str]] = None
    gold_checklist: Optional[List[GoldConceptItem]] = None
    expert_reference_note: Optional[str] = None


class FailureModeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    definition: str = ""
    severity: str = "blocker"  # 'blocker' | 'tolerable'


class FailureModeUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    definition: Optional[str] = None
    severity: Optional[str] = None


class AssignFailureModeRequest(BaseModel):
    review_ids: List[int]
    failure_mode_id: int


class ModelSpec(BaseModel):
    provider: str  # 'mock' | 'omlx' | 'openai' | 'anthropic' | 'gemini' | 'openrouter'
    model_id: str
    temperature: float = Field(default_factory=lambda: settings.defaults.model.temperature)
    max_tokens: int = Field(default_factory=lambda: settings.defaults.model.max_tokens)
    enable_thinking: Optional[bool] = None  # None = model default; False/True = oMLX chat_template_kwargs
    # Anthropic output_config.effort on adaptive-thinking Claude models; None = the model's default.
    effort: Optional[Literal["low", "medium", "high", "xhigh", "max"]] = None


class PromptTextFields(BaseModel):
    system_prompt: str
    choose_system_prompt: str
    task_single: str
    task_contrast: str
    task_choose: str


class PromptTemplateCreate(PromptTextFields):
    name: str = Field(min_length=1, max_length=120)
    notes: str = ""


class PromptVersionCreate(PromptTextFields):
    notes: str = ""


class ExperimentLaunchRequest(BaseModel):
    benchmark_id: int
    models: List[ModelSpec]
    prompt_modes: List[str] = Field(default_factory=lambda: ["position_only"])
    board_reps: List[str] = Field(default_factory=lambda: ["structured_xgid"])
    # Saved prompt versions to run (a matrix dimension, like prompt_modes); empty = built-in wording.
    prompt_template_ids: List[int] = Field(default_factory=list)
    framing_mode: Optional[str] = None
    # Repeated samples per item, so pass rates carry less sampling noise (confidence intervals in analytics).
    n_samples: int = Field(default=1, ge=1, le=10)


class ExternalTraceItem(BaseModel):
    benchmark_item_id: Optional[int] = None
    xgid: Optional[str] = None
    sample_index: int = Field(default=0, ge=0)
    rendered_prompt_text: str = ""
    response_text: str = ""
    thinking_trace: Optional[str] = None
    latency_ms: int = Field(default=0, ge=0)
    tokens_per_sec: float = Field(default=0.0, ge=0.0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thinking_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    error_message: Optional[str] = None


class ExternalTraceImportRequest(BaseModel):
    benchmark_id: int
    source_app: str = Field(default="neondojo", min_length=1, max_length=64)
    model_provider: Optional[str] = Field(default=None, max_length=64)
    model_id: str = Field(..., min_length=1, max_length=160)
    effort: Optional[Literal["low", "medium", "high", "xhigh", "max"]] = None
    prompt_label: Optional[str] = Field(default=None, max_length=120)
    prompt_mode: str = Field(default="engine_grounded", min_length=1, max_length=32)
    board_rep: str = Field(default="external_custom", min_length=1, max_length=64)
    framing_mode: str = Field(default="item_default", min_length=1, max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)
    traces: List[ExternalTraceItem] = Field(..., min_length=1)


class ProviderSettingsUpdate(BaseModel):
    omlx_base_url: Optional[str] = None
    omlx_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_base_url: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None


class ReviewSessionCreate(BaseModel):
    benchmark_id: int
    name: str = "Expert Error Analysis Session"
    blind_mode: bool = True
    reveal_policy: str = "per_position"  # 'per_position' | 'strict_blind'
    seed: Optional[int] = None
    run_ids: Optional[List[int]] = None


class ReviewUpdateRequest(BaseModel):
    verdict: Optional[str] = None  # 'pass' | 'fail' | '' (clear)
    open_coding_note: Optional[str] = None
    non_model_issue: Optional[bool] = None
    failure_mode_ids: Optional[List[int]] = None
    checked_concepts: Optional[List[str]] = None
    rank_order: Optional[int] = None


class InlineAnnotationCreate(BaseModel):
    start_offset: int = 0
    end_offset: int = 0
    selected_text: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    comment: str = ""


class PositionRankingEntry(BaseModel):
    review_id: int
    rank_order: int = Field(..., ge=1)


class PositionRankingRequest(BaseModel):
    rankings: List[PositionRankingEntry]


class ValidateMoveRequest(BaseModel):
    from_pt: int
    to_pt: int


class BundleImportRequest(BaseModel):
    bundle: dict[str, Any]


class LLMJudgeRunRequest(BaseModel):
    session_id: int
    failure_mode_id: Optional[int] = None  # None = overall binary quality judge
    name: Optional[str] = None
    # 'omlx' | 'mock' | 'openai' | 'anthropic' | 'gemini' | 'openrouter'
    judge_provider: str = Field(default_factory=lambda: settings.judge.default_provider)
    judge_model_id: str = Field(default_factory=lambda: settings.judge.default_model_id)
    prompt_template: Optional[str] = None
    few_shot_count: int = Field(default_factory=lambda: settings.judge.few_shot_count, ge=0, le=12)
    target_splits: List[str] = Field(default_factory=lambda: ["train", "dev", "test"])
    labeled_only: bool = True
    temperature: float = Field(default_factory=lambda: settings.defaults.judge.temperature)
    max_tokens: int = Field(default_factory=lambda: settings.defaults.judge.max_tokens)
    enable_thinking: Optional[bool] = False
    effort: Optional[Literal["low", "medium", "high", "xhigh", "max"]] = None
