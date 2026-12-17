"""Application configuration via environment variables using pydantic-settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Banking Complaint Triage Agent"
    debug: bool = False
    log_level: str = "INFO"

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://postgres@localhost:5432/complaints_db"
    )
    test_database_url: str = Field(
        default="sqlite+aiosqlite:///./test.db"
    )

    # LLM Provider: "openrouter" or "azure_openai"
    llm_provider: str = "openrouter"

    # OpenRouter (primary) — OpenAI-compatible, different base URL
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_site_url: str = "http://localhost:8000"   # sent as HTTP-Referer
    openrouter_site_name: str = "Banking Complaint Triage Agent"

    # Azure OpenAI (stub — wired in Phase 3)
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = "2024-02-01"
    azure_openai_deployment: str = ""

    # LLM limits
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    daily_token_budget: int = 500_000

    # Rate limiting (requests per minute per IP)
    rate_limit_per_minute: int = 30

    # Approval rules
    auto_resolve_max_amount: float = 5_000.0   # PKR threshold above which → human review


settings = Settings()
