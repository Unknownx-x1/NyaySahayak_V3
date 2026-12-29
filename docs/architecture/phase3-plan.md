# Phase 3 implementation plan

## What Phase 2 supplies
`DocumentPage.extracted_text` + 1-based `page_number` (logical pages for docx/txt), persisted via
idempotent `process_document(doc_id, db)`. Celery worker (concurrency 2) runs `process_document`;
`_queue`/`_broker_up` pattern in `documents.py` for async dispatch. Tests: SQLite + TestSession,
cookie CSRF via `x-csrf-token` header. Frontend case workspace at `cases/[id]/*` + typed `lib/api.ts`.

## Architecture
Two-layer extraction, provenance-first:
1. **Rules baseline** (`app/intel/rules.py`, deterministic, always runs, `extraction_method=rules_v1`):
   classification signals, pattern entities (honorifics, S/o D/o W/o, company suffixes, role headers),
   sentence facts with cue-word epistemics (never "established fact"), prayer/counter-claim claims,
   provision/amount/date/evidence regexes with exact-text capture and precision tracking.
2. **LLM enhancement** (`app/intel/providers.py` over existing `LLMProvider.complete`):
   OpenAI / Gemini / Ollama / Stub (raises — never fake output). Untrusted doc text delimited and
   labeled; JSON-schema-validated (Pydantic); every quote must be a substring of a real page or the
   item is flagged NEEDS_CLARIFICATION, never silently accepted.

## Key decisions
- Items reference `document_id` (CASCADE) + snapshot `page_number`/`quote_text` (no page FK) so Phase 2
  reprocessing can never silently wipe intelligence; validation happens at write time.
- `ExtractionRun` per attempt (engine recorded: `rules_v1` or `provider:model`); re-runs append history,
  reads use latest completed run. Idempotent within a run via normalized dedupe keys.
- Conservative resolution: mentions stay separate unless exact normalized match; similar names never merge.
- No IPC→BNS style mapping, no paid-status inference, contradiction candidates are review flags only.
- Review: PENDING_REVIEW → ACCEPTED/REJECTED/CORRECTED/NEEDS_CLARIFICATION; corrections write
  `corrected_*` + reviewer identity, originals immutable.
- Chunking: page groups ≤ `INTEL_MAX_CHARS_PER_CALL`; LLM timeouts + 2 retries; partial failures recorded
  in run stats, never converted to success. No whole-case single prompts.
- API: `POST /documents/{id}/extract`, `GET /documents/{id}/extraction`, `GET /cases/{id}/intelligence`
  (summary), `GET /cases/{id}/intelligence/{kind}`, `PATCH .../{kind}/{item_id}` review — all under
  existing auth + `require_case_access` + CSRF + rate-limit conventions.
- Frontend: `cases/[id]/intelligence` overview + `cases/[id]/intelligence/[kind]` generic table with
  per-kind columns, quote/source links to the document viewer, list-only (no graph), all states.
