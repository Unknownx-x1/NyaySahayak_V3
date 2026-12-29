# RAG Architecture (Phase 4) — Case-Aware Retrieval & Grounded Answers

## 1. Pipeline

```
Question
  -> auth + case authorization (require_case_access, owner-scoped conversations)
  -> query understanding (deterministic rules: category + phrases/amounts/provisions/dates/pages)
  -> query embedding (optional; failure degrades to keyword, never blocks)
  -> hybrid retrieval (vector + full-text + keyword + structured), all SQL-scoped to (org, case)
  -> Reciprocal Rank Fusion (k=RAG_RRF_K, default 60)
  -> deterministic local rerank -> top RAG_TOP_K
  -> page-guard + relevance floor (insufficient-evidence when ungroundable)
  -> grounded generation (LLM with strict JSON, else extractive composer)
  -> citation validation (every citation rebuilt from retrieved candidates)
  -> persist user + assistant messages, citation rows, retrieval trace, audit
```

Synchronous and bounded: top-K cap, `RAG_MAX_CONTEXT_CHARS` context cap, LLM timeout.
Streaming/SSE is deferred (documented limitation). Rate limited (20 asks/min).

## 2. Chunking (`app/rag/chunking.py`)

Source: Phase 2 `DocumentPage` rows with `processing_status=COMPLETED`. Paragraph-aware
(target `RAG_CHUNK_CHARS`, overlap `RAG_CHUNK_OVERLAP`), short headings kept with the next
paragraph, char offsets verified against page text in tests. Never crosses document
boundaries. Each `document_chunks` row snapshots `page_number` + `page_ref_id` (no page FK)
so reprocessing cannot rewrite provenance. `chunk_index` is per-document; unique
`(document_id, chunk_index)`.

## 3. Embeddings (`app/rag/embeddings.py`)

Provider-independent, stdlib+httpx only: OpenAI (`/embeddings`, batches of 100), Gemini
(`embedContent`), Ollama (`/api/embed`), `stub` (no vectors). `resolve_embedding()` returns
`(provider|None, model_id, dim)` and **never raises**: unconfigured/unknown models resolve
to `(None, 'none', 0)` so retrieval degrades to keyword search instead of failing.

Storage: `chunk_embeddings(chunk, model, dim, Vector)` with unique `(chunk, model, dim)`.
The `Vector` column has **no fixed dimension**; every vector query prefilters
`(model == active AND dim == active)`, so incompatible models can never mix. Dimension
defaults per model id (`DEFAULT_DIMS`); unknown models require explicit `EMBEDDING_DIM`,
otherwise resolution refuses. A provider dim mismatch at index/ask time raises and is
caught: chunks stand, vectors stay absent, answers stay keyword-grounded — fake vectors
are never stored. Exact cosine search (`<=>`) is used; HNSW indexing is deferred until
case files reach a scale that needs it.

## 4. Hybrid retrieval (`app/rag/retrieval.py`)

| Method | Engine | Scope | Notes |
|---|---|---|---|
| Vector | pgvector `<=>`, prefiltered | PostgreSQL only | skipped when provider missing or dim mismatched |
| Full-text | `plainto_tsquery` + `ts_rank` over `tsv` TSVECTOR + GIN | PostgreSQL only | populated at insert via `func.to_tsvector` |
| Keyword | token coverage + quoted-phrase, literal (amount/provision/date) and document-name bonuses | all dialects | SQLite-safe; doc-name match reaches filename-only hits |
| Structured | Phase 3 latest-completed-run items, routed by query category | all dialects | review status surfaced, never a filter; relevance floor 0.5 |

Category->kinds routing plus a money exception: `FINANCIAL_LOOKUP` searches both
`financials` and `facts`, because facts carry the epistemic labels and attributions that
normalized amount rows lack. `DOCUMENT_SUMMARY` with zero lexical hits falls back to the
opening chunk of each document (same case only, deterministic).

Fusion: Reciprocal Rank Fusion `sum(1/(k+rank))` over named method lists; chunk duplicates
merge methods/ranks. Rerank: `0.55*rrf_norm + 0.45*lexical + 0.05*accepted/corrected bonus`;
contradiction questions get cross-document diversity in the top slots. Scores are
retrieval diagnostics stored in the message trace — never shown as legal confidence.

Query understanding (`app/rag/query.py`) is rules-only: 11 categories, tie-breaks toward
the more specific intent (contradiction > evidence > claim > fact > party). Classification
never widens authorization: every retrieval step re-applies org/case scoping in SQL.

## 5. Grounded generation (`app/rag/answers.py`, `app/rag/orchestrate.py`)

Context entries are `[S1..Sn]` with document name, page, epistemic and review labels.
The LLM must return strict JSON (`answer/key_points/citations/limitations/epistemic_notes/
insufficient_evidence`); invalid JSON/schema raises and falls back. With no LLM (or on
provider failure) the **extractive composer** answers from real retrieved quotes with the
same validation — labeled non-generative in `limitations`, never presented as analysis.

Refusal gates before generation:
- **Page guard**: referenced page(s) absent from the whole case -> insufficient.
- **Relevance floor**: best lexical score at/below 0.5 with no structured/FTS/vector
  support -> insufficient (comparison/summary questions exempt: they match weakly by nature).

**Citation validation** (non-negotiable): each citation must reference a retrieved `[Sn]`;
document must still be in the case; page must still exist; quote must be a verbatim
substring of the candidate text (else the candidate's own stored quote is used, else the
citation is dropped). Citations served to the UI are **rebuilt from candidates**, never
from LLM-written text. Zero valid citations -> the insufficient-evidence template, not a
hedged guess. One stricter regeneration attempt precedes surrender.

Epistemic safety: `Alleged —`/`Admitted —`/`Denied —`/`Disputed —` prefixes preserved from
extraction; contradictions show both sides with citations and no verdict; missing
information is stated, never filled from general legal knowledge.

## 6. Conversations & lifecycle

`case_conversations` (owner-scoped: users see only their own; guessed ids 404),
`conversation_messages` (user + assistant; assistant rows carry the validated `answer`
JSON, retrieval trace, engine label and the `index_version` at ask time),
`answer_citations` (snapshot rows: doc/page/quote survive reindex; no chunk FK).
`case_index_state.version` bumps on every index write; messages with an older version
render a stale-snapshot banner.

`index_document` is idempotent (delete doc chunks/embeddings, recreate); a model switch
replaces embeddings instead of mixing. It is auto-queued after successful
`process_document` (best-effort; inline when the broker is down, never failing
processing) and via `POST /cases/{id}/index` (per-doc Celery tasks when the broker is
up, inline otherwise). Document delete cascades chunks+embeddings (ORM + FK); prior
answers keep their snapshot citations.

## 7. Security

Retrieval filters `(organization_id, case_id)` in SQL on every method; conversation
endpoints 404 across users/cases (no existence leak); viewer role may ask (read op);
index/reindex requires edit. Retrieved text is untrusted evidence: prompt-injection
fixtures prove injected instructions are quoted, never followed. Audit: `rag.conversation.*
`, `rag.asked` (lengths/counts only), `rag.index.requested`. No document content in logs.

## 8. Evaluation

`tests/test_phase4.py` embeds a deterministic suite: known Q/A pairs with expected
document+page (recall, citation correctness against stored page text, coverage,
faithfulness) plus adversarial asks (invented page, ignore-documents, cross-org fishing,
allegation-as-proof, pick-a-winner, nonexistent exact quote). Unsupported claims must
produce `insufficient_evidence` with zero citations. No LLM-as-judge: all checks are
deterministic source comparisons.
