# API Conventions

Base path `/api/v1`. REST/JSON, centralised error envelope `{error:{code,message}}` (pp/core/errors.py). Health: `GET /api/v1/health` (liveness), `GET /api/v1/health/ready` (DB+Redis). Pydantic validation on all inputs from Phase 1. CORS allow-list via `CORS_ORIGINS`.
