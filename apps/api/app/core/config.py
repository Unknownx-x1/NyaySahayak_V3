from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_name: str = "NyaySahayak API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "postgresql+psycopg://nyay:nyay@localhost:5432/nyaysahayak"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = ["http://localhost:3000"]
    secret_key: str = "change-me-in-production"
    llm_provider: str = "stub"  # stub | openai | gemini | ollama
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""  # Ollama host, e.g. http://localhost:11434
    intel_max_chars_per_call: int = 12000
    intel_max_pages_per_doc: int = 100
    intel_llm_timeout_s: int = 60
    embedding_provider: str = "stub"
    embedding_model: str = ""
    embedding_api_key: str = ""
    embedding_base_url: str = "http://localhost:11434"
    embedding_dim: int = 0  # 0 = provider default; set explicitly for self-hosted models with nonstandard dims
    rag_chunk_chars: int = 1200
    rag_chunk_overlap: int = 200
    rag_top_k: int = 8
    rag_max_context_chars: int = 12000
    rag_rrf_k: int = 60
    rag_ask_timeout_s: int = 120
    ocr_provider: str = "stub"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "nyaysahayak-docs"
    s3_access_key: str = "nyayminio"
    s3_secret_key: str = "change-me-minio-secret"
    storage_backend: str = "s3"  # s3 | local
    local_storage_dir: str = "./storage"
    max_upload_mb: int = 25
    max_pages: int = 2000
    min_text_chars_per_page: int = 20

def get_settings() -> Settings:
    return Settings()


def validate_production(s: Settings) -> None:
    """Fail fast when production would run on placeholder secrets.

    Development keeps convenient defaults; production must not silently
    inherit them. Called once at application startup."""
    if (s.environment or "").lower() != "production":
        return
    missing = []
    if not s.secret_key or s.secret_key == "change-me-in-production":
        missing.append("SECRET_KEY")
    if s.storage_backend == "s3" and (not s.s3_secret_key or s.s3_secret_key == "change-me-minio-secret"):
        missing.append("S3_SECRET_KEY")
    if missing:
        raise RuntimeError(
            f"Refusing to start in production without real secrets: {', '.join(missing)}. "
            "Set them via environment variables (never commit .env).")
