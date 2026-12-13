"""Application configuration for PharmaNex backend."""

from functools import lru_cache
import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
_IS_VERCEL = bool(os.getenv("VERCEL"))
_DEFAULT_STORAGE_ROOT = Path("/tmp/pharmanex") if _IS_VERCEL else (ROOT_DIR / "backend" / "storage")


class Settings(BaseSettings):
    """Server-side configuration; secrets never leave the backend."""

    model_config = SettingsConfigDict(
        env_prefix="PHARMANEX_",
        env_file=str(ROOT_DIR / ".env"),
        extra="ignore",
    )

    env: str = "development"
    demo_mode: bool = True
    auth_secret: str = "pharmanex-local-dev-secret-do-not-use-in-prod"
    database_path: Path = _DEFAULT_STORAGE_ROOT / "pharmanex.db"
    storage_dir: Path = _DEFAULT_STORAGE_ROOT / "documents"
    report_dir: Path = _DEFAULT_STORAGE_ROOT / "reports"
    internal_data_dir: Path = ROOT_DIR / "data" / "internal"

    max_pdf_bytes: int = 26_214_400  # 25 MB
    max_pdf_pages: int = 120
    max_files_per_conversation: int = 10

    agent_timeout_seconds: float = 10.0
    max_concurrent_agents: int = 6
    enable_live_external: bool = True

    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    pubmed_email: str = "pharmanex-research@example.org"
    epo_ops_consumer_key: str | None = None
    epo_ops_consumer_secret: str | None = None
    iqvia_api_key: str | None = None
    un_comtrade_subscription_key: str | None = None
    openfda_api_key: str | None = None
    openalex_api_key: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.report_dir.mkdir(parents=True, exist_ok=True)
    return settings
