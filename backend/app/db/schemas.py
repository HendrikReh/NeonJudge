"""Pydantic request/response schemas aligned with Hamel Husain's Evals FAQ."""

from __future__ import annotations

from typing import Annotated, Any, Literal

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
    target_move: str | None = None
    contrast_move: str | None = None
    archetype_tags: list[str] = Field(default_factory=list)
    gold_checklist: list[GoldConceptItem] = Field(default_factory=list)
    expert_reference_note: str = ""


class BenchmarkItemUpdate(BaseModel):
    framing_mode: ItemFraming | None = None
    dataset_split: DatasetSplit | None = None
    target_move: str | None = None
    contrast_move: str | None = None
    archetype_tags: list[str] | None = None
    gold_checklist: list[GoldConceptItem] | None = None
    expert_reference_note: str | None = None


class FailureModeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    definition: str = ""
    severity: Severity = "blocker"


class FailureModeUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    definition: str | None = None
    severity: Severity | None = None


class AssignFailureModeRequest(BaseModel):
    review_ids: list[int]
    failure_mode_id: int


class ModelSpec(BaseModel):
    provider: str  # one of PROVIDERS at launch; stored runs may name an external source
    model_id: str
    temperature: float = Field(default_factory=lambda: settings.defaults.model.temperature)
    max_tokens: int = Field(default_factory=lambda: settings.defaults.model.max_tokens)
    enable_thinking: bool | None = None  # None = model default; False/True = oMLX chat_template_kwargs
    # Anthropic output_config.effort on adaptive-thinking Claude models; None = the model's default.
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None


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
    models: list[ModelSpec]
    prompt_modes: list[PromptMode] = Field(default_factory=lambda: ["position_only"])
    board_reps: list[BoardRep] = Field(default_factory=lambda: ["structured_xgid"])
    # Saved prompt versions to run (a matrix dimension, like prompt_modes); empty = built-in wording.
    prompt_template_ids: list[int] = Field(default_factory=list)
    framing_mode: Literal["single_best", "contrast", "choose_move"] | None = None  # None = each item's own
    # Repeated samples per item, so pass rates carry less sampling noise (confidence intervals in analytics).
    n_samples: int = Field(default=1, ge=1, le=10)

    @field_validator("models")
    @classmethod
    def _providers_known(cls, models: list[ModelSpec]) -> list[ModelSpec]:
        for m in models:
            _known_provider(m.provider)
        return models


class ExternalTraceItem(BaseModel):
    benchmark_item_id: int | None = None
    xgid: str | None = None
    sample_index: int = Field(default=0, ge=0)
    rendered_prompt_text: str = ""
    response_text: str = ""
    thinking_trace: str | None = None
    latency_ms: int = Field(default=0, ge=0)
    tokens_per_sec: float = Field(default=0.0, ge=0.0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thinking_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    error_message: str | None = None


class ExternalTraceImportRequest(BaseModel):
    benchmark_id: int
    source_app: str = Field(default="neondojo", min_length=1, max_length=64)
    model_provider: str | None = Field(default=None, max_length=64)
    model_id: str = Field(..., min_length=1, max_length=160)
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    prompt_label: str | None = Field(default=None, max_length=120)
    prompt_mode: str = Field(default="engine_grounded", min_length=1, max_length=32)
    board_rep: str = Field(default="external_custom", min_length=1, max_length=64)
    framing_mode: str = Field(default="item_default", min_length=1, max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)
    traces: list[ExternalTraceItem] = Field(..., min_length=1)


class ProviderSettingsUpdate(BaseModel):
    omlx_base_url: str | None = None
    omlx_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    openrouter_api_key: str | None = None


class ReviewSessionCreate(BaseModel):
    benchmark_id: int
    name: str = "Expert Error Analysis Session"
    blind_mode: bool = True
    reveal_policy: RevealPolicy = "per_position"
    seed: int | None = None
    run_ids: list[int] | None = None


class ReviewUpdateRequest(BaseModel):
    verdict: str | None = None  # 'pass' | 'fail' | '' (clear)
    open_coding_note: str | None = None
    non_model_issue: bool | None = None
    failure_mode_ids: list[int] | None = None
    checked_concepts: list[str] | None = None
    rank_order: int | None = None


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
    rankings: list[PositionRankingEntry]


class ValidateMoveRequest(BaseModel):
    from_pt: int
    to_pt: int


class BundleImportRequest(BaseModel):
    bundle: dict[str, Any]


class LLMJudgeRunRequest(BaseModel):
    session_id: int
    failure_mode_id: int | None = None  # None = overall binary quality judge
    name: str | None = None
    judge_provider: Annotated[str, AfterValidator(_known_provider)] = Field(default_factory=lambda: settings.judge.default_provider)
    judge_model_id: str = Field(default_factory=lambda: settings.judge.default_model_id)
    prompt_template: str | None = None
    few_shot_count: int = Field(default_factory=lambda: settings.judge.few_shot_count, ge=0, le=12)
    target_splits: list[DatasetSplit] = Field(default_factory=lambda: ["train", "dev", "test"])
    labeled_only: bool = True
    temperature: float = Field(default_factory=lambda: settings.defaults.judge.temperature)
    max_tokens: int = Field(default_factory=lambda: settings.defaults.judge.max_tokens)
    enable_thinking: bool | None = False
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
