# Deployment

## Prerequisites

Docker Engine + Compose v2, 4 GB RAM free. No code changes needed for local up.

## Local stack

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Services: `db` (pgvector/pg16, :5432), `redis` (:6380→6379), `silo`
(S3-compatible, :9000, console :9001), `api` (:8000), `worker` (Celery),
`web` (:3000). Health-gated startup via `depends_on: service_healthy`.
Migrations are NOT automatic — run them explicitly after startup (see below).
CI validates `alembic upgrade head` against pgvector.

Health: `GET http://localhost:8000/api/v1/health`. Web: `http://localhost:3000`.

## Database migrations (explicit step)

```powershell
docker compose exec api alembic upgrade head
```

Run this after first startup and after every update that ships new migrations.
`downgrade` is supported per-revision but restoring from backup is the safer
rollback; never run destructive commands against the live volume.

## Production configuration

Set in the deployment environment (never commit `.env`):

- `SECRET_KEY` — strong random; startup refuses placeholders when
  `ENV=production`.
- `DATABASE_URL`, `REDIS_URL` — managed instances; keep volume data persistent.
- `S3_*` — real bucket + rotated keys (Silo ↔ AWS S3 compatible via boto3;
  AWS compatibility itself is NOT verified — test against your target first).
- `CORS_ORIGINS`, cookie flags, `LLM_*` / `EMBEDDING_*` keys, or keep `stub`
  for rules-only operation.
- `MAX_UPLOAD_MB`, `OCR_PROVIDER` (`tesseract` image includes binaries).

Never run `docker compose down -v` against a live environment; use a separate
`--project-name` for destructive testing.

## Operating

- Worker scale: `--concurrency=2` default; raise for large backlogs.
- Logs: `docker compose logs -f api worker`; requests carry request IDs, tasks
  carry task IDs (no passwords/tokens/keys/full document text).
- Troubleshooting: see `docs/operations/troubleshooting.md`.
