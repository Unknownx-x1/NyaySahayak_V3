# Phase 3 — Document Intelligence & Structured Extraction

## Pipeline

Phase 2 pages → `POST /documents/{id}/extract` → `ExtractionRun` (QUEUED) → Celery `extract_intelligence`
task → `run_extraction` (rules baseline, always) → optional LLM pass (only when a real provider is
configured) → provenance validation → case-level contradiction pass → COMPLETED / PARTIAL / FAILED.

The upload-style `_queue`/`broker_up` pattern is reused: with no reachable broker the run stays QUEUED
and the worker or a retry picks it up later. Extraction never runs inside request handlers.

## Two-layer engine

**Rules baseline** (`app/intel/rules.py`, `extraction_method=rules_v1`, deterministic, dependency-free):
filename + content-signal classification (user `document_category` preserved alongside the prediction);
pattern entities (role lines, honorifics, S/o–D/o–W/o relations, M/s companies, advocates, judges,
witness IDs, courts) with exact-normalized-match merging only; sentence facts with cue-word epistemics
(ALLEGATION / ADMISSION with speaker attribution / DENIAL / DOCUMENTARY_STATEMENT for operative
court language / UNKNOWN — never an established fact); prayer/counter-claim claims (denials are never
counterclaims); date events with explicit precision (exact/month/year/range/relative/unknown, relative
dates never normalized); provisions captured verbatim (no IPC→BNS mapping, ever); one evidence row per
exhibit marker with mentioned/attached/contained/unclear presence; Indian-format amounts (₹, Rs.,
lakh/crore, number-words) with payment_status stuck at `unknown` unless explicitly stated.

**LLM enhancement** (`app/intel/providers.py`): OpenAI / Gemini / Ollama over the existing
`LLMProvider.complete` shape, plus a Stub that raises instead of returning text. Document text is
delimited and labeled untrusted; prompts forbid inventions and old↔new-law mapping. Responses are
parsed into Pydantic `LLMExtraction` (invalid JSON, missing fields, bad confidences → `LLMError`),
then every item passes `validate_quote`: the quote must be a verbatim substring of the cited real page,
otherwise the item persists as NEEDS_CLARIFICATION with an `[auto]` flag — never silently accepted.
Timeouts (`tenacity`-free, httpx/request timeouts + 2 chunk retries) and partial chunk failures produce
PARTIAL runs with per-chunk errors in `run.stats`, never silent success.

## Provenance model

Every item stores `document_id` (FK CASCADE), snapshot `page_number` + verbatim `quote_text`
(no page FK — Phase 2 reprocessing can never delete intelligence), `extraction_method`,
`extraction_run_id`, `confidence`. Entity mentions carry page + offsets. New runs supersede older
output in listings (latest completed run per document); review history survives in `audit_logs`.
Corrections write `corrected_field`/`corrected_text` + reviewer identity and keep originals immutable.

## Review

PENDING_REVIEW → ACCEPTED / REJECTED / CORRECTED; NEEDS_CLARIFICATION for failed validation.
`PATCH /cases/{id}/intelligence/{kind}/{item_id}` with whitelisted correctable fields per kind
(reviewer can correct values, never provenance). All review actions are audited.

## API (`/api/v1`)

`POST /documents/{id}/extract` (edit rights, 409 unless text is processed) · `GET /documents/{id}/extraction`
(latest run + per-kind counts) · `GET /cases/{id}/intelligence` (summary: documents, totals, pending) ·
`GET /cases/{id}/intelligence/{kind}` (9 kinds, search + review_status + epistemic filters + pagination) ·
`PATCH .../{kind}/{item_id}` (review). All endpoints enforce org/case isolation (cross-tenant → 404),
CSRF on mutations, rate limits on extraction triggers.

## Configuration

`LLM_PROVIDER=stub|openai|gemini|ollama` (default `stub` → honest rules-only runs labeled `rules_v1`),
`LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, `INTEL_MAX_CHARS_PER_CALL` (12000),
`INTEL_MAX_PAGES_PER_DOC` (100), `INTEL_LLM_TIMEOUT_S` (60). Provider packages stay optional:
missing `openai`/`google-generativeai` surfaces as `LLMUnavailable` in run stats, never as fake output.

## Trust rules (tested)

Allegations never auto-promote; admissions keep attribution; contradiction candidates are review flags
whose reasons never accuse; no invented dates, mappings, payments, or counterclaims; injection text is
stored as content and never changes system behavior; a stub engine is always labeled `rules_v1`.
