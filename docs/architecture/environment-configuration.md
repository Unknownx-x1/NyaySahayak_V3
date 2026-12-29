# Environment Configuration

Copy `.env.example` to `.env` (git-ignored). Settings via pydantic-settings (pp/core/config.py): DATABASE_URL, REDIS_URL, SECRET_KEY, CORS_ORIGINS, provider names/keys, S3. Dev defaults are insecure-by-design and must be overridden in production. Never commit secrets; CI uses ephemeral service credentials.

Phase 4 additions: `EMBEDDING_PROVIDER` (`stub` = no vectors; keyword + full-text + structured retrieval) with `EMBEDDING_MODEL`/`EMBEDDING_API_KEY`/`EMBEDDING_BASE_URL` for `openai`/`gemini`/`ollama`, and `EMBEDDING_DIM` (0 = provider default; set for self-hosted models — mismatches are refused, never guessed). With `LLM_PROVIDER=stub` (default) answers use the extractive composer: real retrieved quotes, same citation validation, labeled non-generative. Retrieval knobs: `RAG_CHUNK_CHARS` (1200), `RAG_CHUNK_OVERLAP` (200), `RAG_TOP_K` (8), `RAG_MAX_CONTEXT_CHARS` (12000), `RAG_RRF_K` (60), `RAG_ASK_TIMEOUT_S` (120).
