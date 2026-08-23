import re
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/codeatlas"
    db_echo: bool = False

    secret_key: str = "insecure-dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    cors_origins: list[str] = ["http://localhost:5173"]

    gemini_api_key: str = ""
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 1536
    gemini_chat_model: str = "gemini-3.6-flash"

    embedding_provider: str = "gemini"
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = "2024-10-21"
    azure_embedding_deployment: str = "text-embedding-3-small"

    llm_provider: str = "gemini"
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "moonshotai/kimi-k3"

    docs_retrieval_limit: int = 12
    docs_section_word_limit: int = 900
    docs_enabled: bool = True

    sync_debounce_seconds: int = 90
    sync_min_interval_seconds: int = 0
    compare_api_file_cap: int = 300

    sync_worker_count: int = 2

    free_monthly_embed_batch_ceiling: int = 400
    pro_monthly_embed_batch_ceiling: int = 5000
    free_doc_section_ceiling: int = 150
    pro_doc_section_ceiling: int = 3000
    free_docs_file_cap: int = 10
    pro_docs_file_cap: int = 30
    free_sync_min_interval_seconds: int = 300

    workspace_dir: str = ".codeatlas-work"
    github_token: str = ""
    max_file_bytes: int = 400 * 1024
    embed_batch_size: int = 100

    @field_validator("database_url", mode="after")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgresql://"):
            value = value.replace("postgresql://", "postgresql+asyncpg://", 1)
            value = re.sub(r"([?&])sslmode=", r"\1ssl=", value)
            value = re.sub(r"[?&]channel_binding=[^&]+", "", value)
            value = value.replace("?&", "?")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
