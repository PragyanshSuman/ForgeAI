"""Central configuration. Every value can be overridden with an environment variable
(or a `backend/.env` file). Nothing secret is hardcoded."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # ---- App ----
    app_env: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    # Comma-separated list of allowed browser origins. Set to your Vercel URL in production.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    # Optional regex for preview deployments, e.g. https://forgeai-.*\.vercel\.app
    cors_origin_regex: str | None = None

    # ---- LLM provider ----
    # ollama | openai | anthropic   ("openai" = any OpenAI-compatible endpoint: Groq, OpenRouter, Together, vLLM, LM Studio...)
    llm_provider: Literal["ollama", "openai", "anthropic", "none"] = "ollama"
    llm_model: str = "qwen2.5:3b"
    # Judge model. Use a DIFFERENT model family from llm_model to reduce self-preference bias.
    judge_provider: Literal["ollama", "openai", "anthropic", "none"] | None = None  # defaults to llm_provider
    judge_model: str | None = "llama3.2:3b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_num_ctx: int = 8192
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    llm_timeout_seconds: float = 300.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.1
    # Reasoning models (e.g. gpt-oss, qwen3) spend output tokens on hidden reasoning. Optional per-role effort
    # ("low"/"medium"/"high" for gpt-oss, "none"/"default" for qwen3) and a minimum output-token budget.
    llm_reasoning_effort: str | None = None
    judge_reasoning_effort: str | None = None
    llm_min_output_tokens: int = 0
    # Client-side throttle per model (0 = off). Set these just under a hosted free tier's limits (e.g. Groq) so a run
    # waits instead of hitting 429s. Provider failures that survive all retries abort the evaluation instead of being
    # scored as agent failures.
    llm_requests_per_minute: int = 0
    llm_tokens_per_minute: int = 0
    judge_requests_per_minute: int | None = None  # defaults to the llm_* values
    judge_tokens_per_minute: int | None = None

    # ---- Embeddings / retrieval ----
    # sentence_transformers (best quality) | tfidf (no torch, low memory - good for free hosting tiers)
    embedding_provider: Literal["sentence_transformers", "tfidf"] = "sentence_transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # ---- Storage ----
    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: Path = BACKEND_DIR / "artifacts"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'forgeai.db').as_posix()}"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None  # e.g. https://<account>.r2.cloudflarestorage.com
    s3_region: str | None = "auto"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_prefix: str = "forgeai"
    demos_dir: Path = REPO_DIR / "demos"
    import_demos_on_startup: bool = True

    # ---- Upload limits ----
    max_upload_mb: int = 25
    max_files_per_run: int = 40
    max_zip_uncompressed_mb: int = 100

    # ---- Factory behaviour ----
    max_clarifying_questions: int = Field(5, le=5)
    max_optimization_iterations: int = Field(3, le=3)
    # The loop keeps fixing while fixable failures remain ("until the evals pass"), bounded by the 3-iteration cap,
    # the budget and the no-gain early stop. Lower it only to deliberately accept a known failure rate.
    quality_threshold: float = 1.0
    eval_target_cases: int = 24
    eval_min_cases: int = 20
    # Budget enforcement (stretch goal): hard caps per factory run.
    max_llm_calls_per_run: int = 900
    max_tokens_per_run: int = 3_000_000
    max_run_minutes: int = 360
    min_iteration_gain: float = 0.0  # stop optimizing when an iteration gains less than this
    max_workers: int = 1  # concurrent factory runs on one instance

    # ---- Tools ----
    tool_timeout_seconds: float = 10.0
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_geocode_url: str = "https://geocoding-api.open-meteo.com/v1/search"

    @field_validator("storage_dir", "demos_dir", mode="before")
    @classmethod
    def _resolve_path(cls, v: str | Path) -> Path:
        p = Path(v)
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @field_validator("database_url", mode="after")
    @classmethod
    def _resolve_sqlite(cls, v: str) -> str:
        prefix = "sqlite:///"
        if v.startswith(prefix):
            p = Path(v[len(prefix):])
            if not p.is_absolute():
                return prefix + (BACKEND_DIR / p).resolve().as_posix()
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_judge_provider(self) -> str:
        return self.judge_provider or self.llm_provider

    @property
    def effective_judge_model(self) -> str:
        return self.judge_model or self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
