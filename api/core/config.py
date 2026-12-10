"""Application configuration loaded from environment / .env."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root = parent of the api/ package
REPO_ROOT = Path(__file__).resolve().parents[2]


def _abs(path_str: str) -> Path:
    """Resolve a possibly-relative path against the repo root."""
    p = Path(path_str)
    return p if p.is_absolute() else (REPO_ROOT / p).resolve()


class Settings(BaseSettings):
    """Runtime settings. All have sensible defaults so the app boots offline."""

    model_config = SettingsConfigDict(
        # Local development accepts either a repository-level .env or the
        # backend-specific api/.env. Environment variables supplied by Render
        # still take precedence over both files.
        env_file=(
            str(REPO_ROOT / ".env"),
            str(REPO_ROOT / "api" / ".env"),
        ),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- LLM ----
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # ---- Paths ----
    model_dir: str = "api/models"
    epl_model_dir: str = "api/models/epl_thai"
    data_dir: str = "api/data"

    # ---- Server ----
    app_env: str = "development"
    cors_origins: str = "http://localhost:3000"
    enable_outcome_experiments: bool = False
    require_real_models: bool = False
    require_epl_models: bool = False
    llm_requests_per_minute: int = 10
    # Shared cap on LLM-route requests per Asia/Bangkok day. Google does not
    # publish a fixed free-tier RPD for gemini-3.5-flash-lite (it is shown per
    # project in AI Studio), so the default is deliberately low. Override with
    # LLM_DAILY_REQUEST_CAP once the project's real RPD is known.
    llm_daily_request_cap: int = 20
    require_deployment_token: bool = False
    deployment_api_token: str = ""

    @property
    def model_path(self) -> Path:
        return _abs(self.model_dir)

    @property
    def epl_model_path(self) -> Path:
        return _abs(self.epl_model_dir)

    @property
    def data_path(self) -> Path:
        return _abs(self.data_dir)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_enabled(self) -> bool:
        return bool(self.google_api_key) and not self.google_api_key.startswith("your-")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
