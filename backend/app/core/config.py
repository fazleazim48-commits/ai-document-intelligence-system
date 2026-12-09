import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(BASE_DIR / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI Document Intelligence System"
    APP_ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    API_KEY: str = "dev-api-key-change-me"
    REQUIRE_AUTH: bool = True
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Storage & Limits
    STORAGE_DIR: str = "/tmp/doc_intel_storage" if os.environ.get("VERCEL") == "1" else str(BASE_DIR / "storage")
    MAX_FILE_SIZE_MB: int = 50
    PDF_BATCH_SIZE: int = 25
    TESSERACT_CMD: str = ""

    # Database
    DATABASE_URL: str = (
        "sqlite:////tmp/doc_intel.db"
        if os.environ.get("VERCEL") == "1"
        else f"sqlite:///{(BASE_DIR / 'doc_intel.db').as_posix()}"
    )

    # Background Processing (Redis + Celery or local fallback)
    USE_CELERY: bool = False
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    MAX_JOB_RETRIES: int = 2

    # AI Provider
    AI_PROVIDER: str = "openai"  # openai | openai_compatible | rule_based
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    AI_MAX_RETRIES: int = 2
    AI_TIMEOUT_SECONDS: int = 60

    # Prompts directory
    PROMPTS_DIR: str = str(ROOT_DIR / "prompts")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def max_file_size_bytes(self) -> int:
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def storage_path(self) -> Path:
        p = Path(self.STORAGE_DIR)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # Auto-detect Tesseract on Windows if not explicitly configured
    if not settings.TESSERACT_CMD:
        for candidate in (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        ):
            if os.path.isfile(candidate):
                settings.TESSERACT_CMD = candidate
                break
    return settings
