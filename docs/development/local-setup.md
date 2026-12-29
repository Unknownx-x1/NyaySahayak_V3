# Local Setup

Prereqs: Node 22, Python 3.12+, Docker.

Docker (full stack, incl. Silo S3 + worker): `copy .env.example .env; docker compose up --build` then web http://localhost:3000, api http://localhost:8000/api/v1/health, Silo console http://localhost:9001. Upload a file to a case and the worker extracts pages automatically (`OCR_PROVIDER=tesseract` in compose; override in `.env`). Object storage runs on PGSTY Silo (`pgsty/silo:RELEASE.2026-12-26T00-00-00Z`, pinned); objects persist in the `miniodata` volume alongside `pgdata`/`redisdata`.

Without Docker: `npm install; npm run build:tokens; npm run build:web` and `cd apps/api; pip install -r requirements-dev.txt; $env:PYTHONPATH='.'; pytest -q; uvicorn app.main:app --reload`. Without Docker there is no broker/worker, so uploads stay `QUEUED` — set `STORAGE_BACKEND=local` and process inline via `process_document(doc_id, db)` (as the test suite does), or run redis + `celery -A app.worker.celery_app worker`.

Migrations: `cd apps/api; alembic upgrade head` (requires Postgres with pgvector). Current head: `0011` (linear chain 0001–0011, single head). Migrations are explicit — nothing runs them automatically at container startup.

RAG needs no keys out of the box: `EMBEDDING_PROVIDER=stub` + `LLM_PROVIDER=stub` give keyword/full-text/structured retrieval with extractive cited answers. To enable vectors, set `EMBEDDING_PROVIDER=openai` (or `gemini`/`ollama`) with a key; to enable generative answers, set `LLM_PROVIDER` the same way. Changing the embedding model reindexes automatically on the next run (old-model rows are replaced, never mixed).

Tesseract is only required for real OCR (Docker image includes it). Without the binary, text PDFs/DOCX/TXT still process; scanned pages record honest `FAILED` pages.
