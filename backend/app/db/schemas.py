"""Pydantic request/response schemas aligned with Hamel Husain's Evals FAQ."""

from __future__ import annotations

from typing import Annotated, Any, List, Literal, Optional

from pydantic import AfterValidator, BaseModel, Field, field_validator

from ..config import settings

# Closed vocabularies: anything else is an HTTP 422 instead of being stored or silently replaced.
ItemFraming = Literal["single_best", "contrast"]
DatasetSplit = Literal["train", "dev", "test"]
Severity = Literal["blocker", "tolerable"]
RevealPolicy = Literal["per_position", "strict_blind"]
PromptMode = Literal["position_only", "engine_grounded"]
# Same ids as prompts.templates.BOARD_REPS and runners.registry.SUPPORTED_PROVIDERS (plus the mock).
BoardRep = Literal["structured_points", "structured_xgid", "ascii_board", "before_after_diff", "vision_png"]
PROVIDERS = ("mock", "omlx", "openai", "openrouter", "anthropic", "gemini")


def _known_provider(value: str) -> str:
    if value.lower() not in PROVIDERS:
        raise ValueError(f"unknown provider {value!r}; use one of {', '.join(PROVIDERS)}")
    return value


class GoldConceptItem(BaseModel):
    id: str
    text: str
    core: bool = True


class BenchmarkCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""


class BenchmarkItemCreate(BaseModel):
    position_id: int
    framing_mode: ItemFraming = "contrast"
    dataset_split: DatasetSplit = "dev"
    target_move: Optional[str] = None
    contrast_move: Optional[str] = None
    archetype_tags: List[str] = Field(default_factory=list)
    gold_checklist: List[GoldConceptItem] = Field(default_factory=list)
    expert_reference_note: str = ""


class BenchmarkItemUpdate(BaseModel):
    framing_mode: Optional[ItemFraming] = None
    dataset_split: Optional[DatasetSplit] = None
    target_move: Optional[str] = None
    contrast_move: Optional[str] = None
    archetype_tags: Optional[List[str]] = None
    gold_checklist: Optional[List[GoldConceptItem]] = None
    expert_reference_note: Optional[str] = None


class FailureModeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    definition: str = ""
    severity: Severity = "blocker"


class FailureModeUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    definition: Optional[str] = None
    severity: Optional[Severity] = None


class AssignFailureModeRequest(BaseModel):
    review_ids: List[int]
    failure_mode_id: int


class ModelSpec(BaseModel):
    provider: str  # one of PROVIDERS at launch; stored runs may name an external source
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
    prompt_modes: List[PromptMode] = Field(default_factory=lambda: ["position_only"])
    board_reps: List[BoardRep] = Field(default_factory=lambda: ["structured_xgid"])
    # Saved prompt versions to run (a matrix dimension, like prompt_modes); empty = built-in wording.
    prompt_template_ids: List[int] = Field(default_factory=list)
    framing_mode: Optional[Literal["single_best", "contrast", "choose_move"]] = None  # None = each item's own
    # Repeated samples per item, so pass rates carry less sampling noise (confidence intervals in analytics).
    n_samples: int = Field(default=1, ge=1, le=10)

    @field_validator("models")
    @classmethod
    def _providers_known(cls, models: List[ModelSpec]) -> List[ModelSpec]:
        for m in models:
            _known_provider(m.provider)
        return models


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
    reveal_policy: RevealPolicy = "per_position"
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
    judge_provider: Annotated[str, AfterValidator(_known_provider)] = Field(default_factory=lambda: settings.judge.default_provider)
    judge_model_id: str = Field(default_factory=lambda: settings.judge.default_model_id)
    prompt_template: Optional[str] = None
    few_shot_count: int = Field(default_factory=lambda: settings.judge.few_shot_count, ge=0, le=12)
    target_splits: List[DatasetSplit] = Field(default_factory=lambda: ["train", "dev", "test"])
    labeled_only: bool = True
    temperature: float = Field(default_factory=lambda: settings.defaults.judge.temperature)
    max_tokens: int = Field(default_factory=lambda: settings.defaults.judge.max_tokens)
    enable_thinking: Optional[bool] = False
    effort: Optional[Literal["low", "medium", "high", "xhigh", "max"]] = None
