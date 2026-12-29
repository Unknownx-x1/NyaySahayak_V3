# Repository Structure

```text
nyaysahayak/
 apps/web        Next.js frontend (marketing + workspace shell)
 apps/api        FastAPI backend, Alembic, Celery worker
 packages/ui     Shared React components (@nyaysahayak/ui)
 packages/design-tokens  tokens.json source of truth + generator
 infrastructure/ Postgres init / infra notes
 docs/           design (phase-01), architecture, development
 scripts/        Dev helper scripts
 docker-compose.yml  db, redis, api, worker, web
```
