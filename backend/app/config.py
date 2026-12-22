"""Application settings: `neonjudge.toml` for tunables, `.env` / environment for secrets and overrides."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

_BACKEND_DIR = Path(__file__).resolve().parent.parent


class HttpConfig(BaseModel):
    timeout_s: float = 120.0
    discovery_timeout_s: float = 4.0
    error_detail_chars: int = 300


class RunnerConfig(BaseModel):
    # Concurrent calls per provider. oMLX serves one local model, so it gets one at a time.
    concurrency: dict[str, int] = {"omlx": 1, "mock": 4}
    default_concurrency: int = 3
    max_attempts: int = 3
    backoff_s: float = 2.0


class GenerationDefaults(BaseModel):
    temperature: float
    max_tokens: int


class DefaultsConfig(BaseModel):
    model: GenerationDefaults = GenerationDefaults(temperature=0.2, max_tokens=4096)
    judge: GenerationDefaults = GenerationDefaults(temperature=0.0, max_tokens=4096)


class JudgeConfig(BaseModel):
    default_provider: str = "omlx"
    default_model_id: str = "Qwen4-35B-A3B-4bit"
    few_shot_count: int = 4
    excerpt_chars: int = 500


class GnubgConfig(BaseModel):
    ply: int = 2
    timeout_s: int = 60


class PricingConfig(BaseModel):
    """USD per 1M tokens as (input, output); the longest model-id prefix that matches wins."""

    as_of: str = ""
    fallback: tuple[float, float] = (2.0, 8.0)
    models: dict[str, tuple[float, float]] = {}


class UiConfig(BaseModel):
    """Frontend defaults, served by GET /api/meta."""

    run_poll_interval_ms: int = 1500
    default_mock_models: list[str] = ["demo-grandmaster-opus", "demo-local-quant-omlx", "demo-concise-gemini"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        toml_file=_BACKEND_DIR / "neonjudge.toml",
        extra="ignore",
    )

    app_name: str = "NeonJudge — Backgammon LLM Checkerplay Evaluator"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8001
    data_dir: Path = _BACKEND_DIR / "data"
    db_path: Path = _BACKEND_DIR / "data" / "neonjudge.db"
    renders_dir: Path = _BACKEND_DIR / "data" / "renders"
    # Browser origins allowed to call the API directly; the Vite dev server proxies /api and needs none.
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]

    # Local oMLX (Apple Silicon OpenAI-compatible server)
    omlx_base_url: str = "http://127.0.0.1:8080/v1"
    omlx_api_key: str = "omlx-local"

    # Hyperscaler endpoints; API keys belong in .env, never in neonjudge.toml
    openai_base_url: str = "https://api.openai.com/v1"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_api_version: str = "2023-06-01"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""

    # Optional GNU Backgammon CLI binary path
    gnubg_bin: str = "gnubg"

    http: HttpConfig = HttpConfig()
    runner: RunnerConfig = RunnerConfig()
    defaults: DefaultsConfig = DefaultsConfig()
    judge: JudgeConfig = JudgeConfig()
    gnubg: GnubgConfig = GnubgConfig()
    pricing: PricingConfig = PricingConfig()
    ui: UiConfig = UiConfig()

    def api_keys(self) -> tuple[str, ...]:
        """Every configured provider key, for redaction: a new `*_api_key` setting is covered automatically."""
        return tuple(getattr(self, name) for name in type(self).model_fields if name.endswith("_api_key"))

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return init_settings, env_settings, dotenv_settings, TomlConfigSettingsSource(settings_cls)


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.renders_dir.mkdir(parents=True, exist_ok=True)
