# Phase 4 Plan — Case-Aware RAG & Grounded Question Answering

## 1. Audit findings (what Phase 4 builds on)

- Models: `Document`/`DocumentPage` (Phase 2, logical pages from 1), Phase 3 `IntelMixin` tables
  (entities/facts/claims/events/legal-references/evidence/financials/contradictions) with
  `extraction_method`, `confidence`, `review_status`, snapshot `page_number`/`quote_text`.
  Intelligence list endpoints scope to latest completed run per document (`_latest_run_ids`).
- LLM access: `app.intel.providers.get_llm_provider()` → provider with `.complete(prompt)`
  (openai/gemini/ollama/stub); stub raises `LLMUnavailable`, never fake text. Phase 4 reuses it.
- Queueing: `broker_up()` socket probe + `celery_app.send_task(...)` in try/except; jobs stay
  QUEUED when the broker is down. Phase 4 indexing follows the same pattern.
- DB/session: `SessionLocal(autoflush=False)`; tests use SQLite in-memory via `create_all`.
  `pgvector==0.4.1` (Python) is installed; PG16 image has the extension (`0001`).
- Retrieval-relevant gaps: no chunks, no embeddings, no tsvector columns, no conversations.
- Constraints discovered: requirements.txt has **no numpy/sklearn** — Phase 4 uses stdlib + httpx
  only (no new dependencies). SQLite tests mean vector/FTS code paths must degrade cleanly
  (dialect checks) and are proven live against Docker Postgres instead.

## 2. Architecture decisions

| Decision | Choice | Why |
|---|---|---|
| Chunk table | `document_chunks` (doc FK CASCADE, page snapshot, char offsets, heading, TSVECTOR col) | Provenance-preserving; cascade matches Phase 2/3 delete semantics |
| Embedding storage | `chunk_embeddings(chunk FK CASCADE, model, dim, embedding Vector w/o fixed dim, unique(chunk,model,dim))` | Dimension-agnostic; incompatible models can never mix (prefilter); no re-migration per model |
| FTS | `tsv TSVECTOR` populated at insert on PG + GIN index in migration only (not metadata, so SQLite `create_all` keeps working) | PG full-text without breaking hermetic tests |
| Vector search | Exact cosine via `<->` prefiltered by org/case/model/dim; HNSW deferred (documented) | Case-file scale; avoids fixed-dim migration churn |
| Query understanding | Deterministic rules (11 categories) | No LLM needed, no auth-bypass surface, testable; documented |
| Answers without LLM keys | Extractive composer (real retrieved quotes + same citation validation) | QA works out-of-the-box, fully honest about being non-generative |
| Ask path | Synchronous, bounded (top-K, context cap, LLM timeout) + rate limit | Simplicity; SSE deferred as documented limitation |
| Reindex | `index_document` = delete doc chunks + recreate (idempotent); auto-queued after successful `process_document` | No duplicate chunks; prior answers keep snapshot citations + stale-version flag |
| Stale answers | `case_index_state.version`; messages record version at ask time | UI banners "based on older snapshot" when index moved on |

## 3. New modules

- `app/rag/chunking.py` — paragraph-aware chunking (chars, overlap, keep short headings with next paragraph).
- `app/rag/embeddings.py` — `EmbeddingUnavailable`; openai/gemini/ollama via httpx (lazy, no new deps); `resolve_embedding()` → (provider|None, model_id, dim).
- `app/rag/query.py` — `classify(question)` → category + constraints (parties hint, amounts, provisions, dates).
- `app/rag/retrieval.py` — vector / FTS / keyword / structured candidates → RRF fusion (k=60, documented) → deterministic rerank. `is_pg(db)` dialect gate.
- `app/rag/answers.py` — context building, LLM prompt + strict JSON, citation validation, extractive fallback, insufficient-evidence.
- `app/rag/orchestrate.py` — `index_document`, `index_case`, `ask_question`, `broker_up` reuse from intel.
- `app/rag/schemas.py` — Pydantic I/O.
- `app/api/v1/rag.py` — conversations CRUD, messages, ask, answer aliases, index endpoints.

## 4. Database (migration 0005)

`document_chunks`, `chunk_embeddings`, `case_conversations`, `conversation_messages`,
`answer_citations`, `case_index_state`. All org/case scoped; FK cascades mirror Phase 2/3.

## 5. Test strategy

- `tests/test_phase4.py`: chunking, idempotency, provider errors, dim-mismatch exclusion,
  keyword/structured retrieval, RRF determinism, rerank, classification, validation (bad citation,
  hallucinated page, unsupported → insufficient), epistemic preservation, injection resistance,
  conversation/case/org isolation, lifecycle (reindex, delete cascade, version bump), API E2E,
  deterministic eval suite (recall, citation correctness/coverage, faithfulness, adversarial set).
- Live (Docker): migration apply, pgvector cosine + tsvector proof, build/api/worker health,
  ask/index over real PG.

## 6. Frontend

`lib/rag.ts` (+ vitest), `cases/[id]/chat` page (sidebar, chat, validated citations → doc pages,
epistemic labels, insufficient-evidence banner, stale-snapshot banner, suggested prompts from case
data with generic fallback), case Overview nav link. No mock answers.
