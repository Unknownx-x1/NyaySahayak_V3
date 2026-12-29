# System Architecture

Modular monorepo: `apps/web` (Next.js) -> `apps/api` (FastAPI, /api/v1) -> PostgreSQL+pgvector / Redis / Celery worker / S3-compatible storage. AI via provider interfaces in `apps/api/app/ai/interfaces.py` (LLM, Embedding, OCR, Storage, Retriever) - Phase 0 stubs only. Background work via Celery (pp/worker.py). Design tokens flow: `packages/design-tokens/tokens.json` -> build.mjs -> `dist/tokens.css` -> Tailwind @theme. No feature logic in Phase 0.
