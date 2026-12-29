# Phase 11 platform audit

Date: 2026-12-30. Scope: full repo (apps/api, apps/web, alembic, CI, compose).
Method: static inspection + direct-call harnesses on SQLite (no Docker daemon,
PostgreSQL, Redis, or network in this environment — live-stack checks are
marked NOT TESTED, not passed).

## Findings

| # | Severity | Subsystem | Finding | Status |
|---|---|---|---|---|
| 1 | High | Extraction jobs | Celery retry under the same run re-inserted items: duplicates + `uq_class_run_doc` IntegrityError on retry. Failed attempts commit partial rows before the wrapper re-queues. | FIXED — `clear_run_items()` on re-entry (`apps/api/app/intel/orchestrate.py`); direct-call probe `RETRY-IDEMPOTENT-OK` |
| 2 | High | Auth | Production started with placeholder `SECRET_KEY` default. | FIXED earlier — startup refuses placeholder secrets in production |
| 3 | Medium | Auth | Password-reset test tokens retained in production table. | FIXED earlier — not retained in production |
| 4 | Medium | Documents | Archive expansion / image pixel caps missing (zip-bomb, decompression risk). | FIXED earlier — caps added |
| 5 | Medium | RAG answers | Benchmark harness read citations from the wrong envelope key and reported 0 citations; product was correct. | FIXED (harness) — `ask_question` returns the serialized message; payload under `["answer"]` |
| 6 | Low | Storage | Local backend path traversal. | OK — `_path()` confines to root; S3 keys are tenant-scoped UUIDs |
| 7 | Low | Downloads | `Content-Disposition` filename. | OK — `safe_filename` allows only `[A-Za-z0-9._-]` |
| 8 | Low | Logging | Provider secrets in logs. | OK — no key/secret/token material in any log call (grep-verified) |
| 9 | Info | Migrations | Chain 0001→0011 linear, single head. Live `upgrade head` runs in CI against pgvector. | OK (static + CI; local PG run NOT TESTED here) |
| 10 | Info | CI | Dependency audit jobs never exercised locally. | NOT TESTED here — `pip-audit` + `npm audit` run in CI |

## Reproduction (finding 1)

Pre-fix, any extraction attempt that failed after persisting the document
classification would fail every retry with a unique-constraint violation and
accumulate duplicate items. Verified fixed by running `run_extraction` twice
under one run id on SQLite: second run COMPLETED, exactly one classification
row, no duplicates.

## Residual risks (accepted)

- pgvector/FTS retrieval paths are dialect-gated; exercised only in CI/Docker,
  not in this environment.
- LLM-backed extraction/answer paths run only with provider keys; here the
  rules + extractive paths are verified and every LLM failure degrades to
  PARTIAL/extractive, never to invention.
