from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Enterprise Knowledge Assistant"
    database_url: str = "postgresql+psycopg://assistant:assistant@localhost:5432/knowledge"
    upload_dir: Path = Path("data/uploads")
    max_upload_bytes: int = 20_000_000
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 5
    similarity_threshold: float = Field(default=0.20, ge=-1, le=1)
    min_query_term_coverage: float = Field(default=0.60, ge=0, le=1)
    retrieval_candidate_multiplier: int = Field(default=4, ge=1, le=20)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimensions: int = 384
    llm_provider: str = "openrouter"
    openrouter_api_key: str | None = None
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_reasoning_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    generation_temperature: float = 0.1
    generation_max_tokens: int = 1000
    evaluation_recall_k: int = Field(default=5, ge=1, le=20)
    evaluation_min_evidence_recall_at_k: float = Field(default=0.90, ge=0, le=1)
    evaluation_min_mrr: float = Field(default=1.0, ge=0, le=1)
    evaluation_max_unsupported_retrieval_rate: float = Field(default=0.10, ge=0, le=1)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
