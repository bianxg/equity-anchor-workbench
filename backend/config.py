"""Application configuration backed by environment variables and .env."""

from __future__ import annotations

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
FRONTEND_DIR = PROJECT_ROOT / "frontend"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Apify Cloud API (optional if ~/.apify/auth.json exists via `apify login`)
    apify_token: str | None = Field(default=None, alias="APIFY_TOKEN")
    apify_forensic_actor_id: str = Field(
        default="galore_star~sec-forensic-screener",
        alias="APIFY_FORENSIC_ACTOR_ID",
    )
    apify_valuation_actor_id: str = Field(
        default="galore_star~sec-reverse-dcf-valuation",
        alias="APIFY_VALUATION_ACTOR_ID",
    )
    apify_transcript_actor_id: str = Field(
        default="galore_star~sec-earnings-call-transcripts",
        alias="APIFY_TRANSCRIPT_ACTOR_ID",
    )
    apify_auth_path: Path = Field(
        default_factory=lambda: Path.home() / ".apify" / "auth.json",
        alias="APIFY_AUTH_PATH",
    )
    apify_timeout_seconds: int = Field(default=180, alias="APIFY_TIMEOUT_SECONDS")

    # Supplemental market APIs
    finnhub_api_key: str | None = Field(default=None, alias="FINNHUB_API_KEY")
    fmp_api_key: str | None = Field(default=None, alias="FMP_API_KEY")
    api_ninjas_api_key: str | None = Field(default=None, alias="API_NINJAS_API_KEY")

    # Optional offline demo mode (forces bundled demo snapshots for supported tickers)
    demo_mode: bool = Field(default=False, alias="DEMO_MODE")

    # Optional local OpenAI-compatible LLM (used only when user clicks one-click earnings card generation)
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")

    # SEC EDGAR fair-access UA
    sec_user_agent: str = Field(
        default="EquityAnchorWorkbench/0.1 (your-email@example.com)",
        alias="SEC_USER_AGENT",
    )

    # Layered cache TTLs
    l1_cache_ttl_days: int = Field(default=7, ge=1, le=90, alias="L1_CACHE_TTL_DAYS")
    l2_daily_ttl_hours: int = Field(default=24, ge=1, le=168, alias="L2_DAILY_TTL_HOURS")
    l2_spot_ttl_minutes: int = Field(default=60, ge=1, le=1440, alias="L2_SPOT_TTL_MINUTES")
    l3_ecosystem_ttl_hours: int = Field(default=6, ge=1, le=72, alias="L3_ECOSYSTEM_TTL_HOURS")
    l3_unstarred_keep_days_normal: int = Field(default=15, ge=7, le=60, alias="L3_UNSTARRED_KEEP_DAYS_NORMAL")
    l3_unstarred_keep_days_dense: int = Field(default=7, ge=3, le=30, alias="L3_UNSTARRED_KEEP_DAYS_DENSE")
    l3_dense_threshold: int = Field(default=40, ge=10, le=200, alias="L3_DENSE_THRESHOLD")
    enable_sec_filing_revalidation: bool = Field(
        default=True,
        alias="ENABLE_SEC_FILING_REVALIDATION",
    )

    # Database path
    db_path: Path = Field(default=DATA_DIR / "workbench.db", alias="DB_PATH")

    # Server
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8765, alias="PORT")


def get_settings() -> Settings:
    return Settings()
