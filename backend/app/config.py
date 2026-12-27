from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration comes from environment variables (12-factor)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # infrastructure
    database_url: str = "postgresql+psycopg://docintel:docintel@localhost:5432/docintel"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "/data/uploads"

    # security
    app_env: str = "development"                 # "production" refuses to start with the default key
    api_key: str = "change-me-dev-key"           # sent as X-API-Key header
    cors_origins: str = "http://localhost:3000"
    max_upload_mb: int = 200                     # per file (1000-page scans are big)
    max_files_per_request: int = 50

    # LLM extraction: provider = ollama | openai | anthropic | gemini | none
    llm_provider: str = "ollama"
    llm_model: str = "qwen2.5:7b"
    llm_base_url: str = "http://localhost:11434"
    ollama_base_url: str = ""                    # Ollama for a local vision model when LLM_PROVIDER is a cloud one (default: LLM_BASE_URL)
    llm_api_key: str = ""
    llm_timeout_s: int = 180
    llm_max_concurrency: int = 2                 # per worker process
    llm_max_input_chars: int = 24000             # longer segments are windowed
    # vision-language fallback for hard scans: page image + OCR text, only when OCR confidence is low
    # or the totals still don't reconcile. "" disables it. Ollama: qwen2.5vl:7b; cloud: same as llm_model.
    vision_model: str = ""                       # may name another provider: "anthropic:claude-opus-5-5"
    anthropic_api_key: str = ""                  # or ANTHROPIC_API_KEY / `ant auth login`
    anthropic_effort: str = "low"                # verbatim copying needs little reasoning
    vision_ocr_conf_threshold: float = 75.0

    # embeddings: provider = fastembed (in-process ONNX, default) | ollama | openai | hash (offline fallback)
    embed_provider: str = "fastembed"
    embed_model: str = "nomic-ai/nomic-embed-text-v1.5-Q"
    embed_cache_dir: str = ""
    embed_dim: int = 768

    # OCR
    ocr_dpi: int = 200
    ocr_conf_threshold: float = 80.0             # below this Tesseract result -> RapidOCR fallback
    ocr_min_words: int = 15
    page_workers: int = 4                        # parallel page OCR processes per document

    # validation
    amount_tolerance: float = 0.02               # currency units allowed for rounding
    review_confidence_threshold: float = 0.75

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
