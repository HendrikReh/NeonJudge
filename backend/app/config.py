from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "NeonJudge — Backgammon LLM Checkerplay Evaluator"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8001
    data_dir: Path = _BACKEND_DIR / "data"
    db_path: Path = _BACKEND_DIR / "data" / "neonjudge.db"
    renders_dir: Path = _BACKEND_DIR / "data" / "renders"

    # Local oMLX (Apple Silicon OpenAI-compatible server)
    omlx_base_url: str = "http://127.0.0.1:8080/v1"
    omlx_api_key: str = "omlx-local"

    # Hyperscaler API keys (optional; configurable via .env or Settings API)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""

    # Optional GNU Backgammon CLI binary path
    gnubg_bin: str = "gnubg"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.renders_dir.mkdir(parents=True, exist_ok=True)
