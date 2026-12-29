# Database Strategy

PostgreSQL 16 + pgvector (pgvector/pgvector:pg16). SQLAlchemy 2.0, Alembic migrations (pps/api/alembic), first migration `0001` enables the `vector` extension. Tenant isolation (org-scoped rows) arrives with Phase 1 models. Migrations run: `cd apps/api; alembic upgrade head` (needs live DB). Embeddings will use pgvector columns in Phase 4.
