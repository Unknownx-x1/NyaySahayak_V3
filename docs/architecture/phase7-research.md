# Phase 7 — Indian Legal Research Engine

Source-grounded statutory intelligence, judgment discovery and case-specific
legal research. PostgreSQL relational tables only; reuses the Phase 4 provider
abstractions (LLM + embeddings) — no second LLM architecture. Never a generic
legal chatbot: every material proposition traces to a retrieved source, and
fixtures are labelled test data, never authorities.

## Source registry (`legal_sources`, seeded, operator-editable)

Five provider interfaces (`app/research/providers.py`): `StatuteProvider`,
`JudgmentProvider`, `LegalSearchProvider`, `LegalRetrievalProvider`,
`CitationMetadataProvider`. Seeded defaults: `india_code`, `egazette`, `sci`,
`high_courts` (all official, `manual` access) plus `fixture_dev` (synthetic).
Live sync refuses to run until `licensing.terms_reviewed=true` is recorded —
no bulk scraping by accident, no CAPTCHA/auth/paywall bypass. Disabled or
unreviewed sources yield an explicit unavailable state, never results.
`sync_source` fails fast on the licensing gate before touching the broker; a
failed sync flips `health` to `failed`, preserves existing records, and keeps
the error on the row.

## Corpus model (`0008_phase7_research`) — global, shared, provenance-first

Corpus rows are global (a statute means the same for every tenant); research
activity (`legal_research_queries`, `legal_research_reports`,
`case_saved_authorities`) carries `organization_id`/`case_id` and is
tenant-isolated. No vector is stored without its source text hash + model.

- `statutes` — title, act number, year, enactment/commencement dates,
  issuing authority, official URL, checksum, `is_fixture`.
- `statutory_versions` — append-only historical texts with effective ranges,
  amendment source, commencement notification. Never overwritten.
- `statutory_provisions` — section, heading, exact text, subsections,
  commencement/effective dates, amendment history, repeal info, FTS.
- `statute_relationships` — REPLACED_BY / AMENDED_BY / CORRESPONDS_TO /
  REPEALED_BY / COMMENCED_BY / INTERPRETED_BY with basis + effective date.
- `judgments` — title, court + level, bench, case number, dates, neutral and
  reported citations, parties, statutes cited, source URL, verification
  status, full text, FTS. Missing metadata stays missing — never invented.
- `judgment_paragraphs` — para number (nullable: unnumbered stays unnumbered),
  verbatim text, extraction method/confidence.
- `judgment_citations` — FOLLOWED / DISTINGUISHED / OVERRULED / … with the
  supporting verbatim quote; anything without explicit judicial language stays
  `CANDIDATE`. Never inferred from a different conclusion.
- `legal_topics`, `legal_propositions` — statements with paragraph/provision
  provenance and origin (COURT_HOLDING vs OBSERVATION vs PARTY_ARGUMENT vs
  REQUIRES_VERIFICATION).
- `legal_document_embeddings` — `(owner_kind, owner_id, model)` unique;
  stale hashes detectable.

## Statutory intelligence

Search by official/common name, act number, year, section, keyword, topic.
`GET /research/provisions/as-of` resolves which version covered a date and
returns an uncertainty warning when none does. `GET /research/transitions`
maps IPC→BNS, CrPC→BNSS, Evidence Act→BSA with the 2024-07-01 commencement
guardrail: sections are never auto-mapped; only ingested CORRESPONDS_TO links
with an authoritative basis count.

## Judgment discovery

Exact case-name/citation/number, court + date + statute + verification
filters, keyword, FTS (pg), vector (pg, model-prefiltered), proposition
search. Fusion is RRF; ranking adds Supreme/High Court and official-source
bonuses. Every hit carries `matched_on` and `methods` — no relevance
percentages, no binding claims from similarity scores.

## Orchestrator (`app/research/orchestrate.py`)

Question → issue/citation/date extraction → case context (claims, facts,
mentioned provisions, key dates; allegations labelled, never trusted as law)
→ statute + judgment + proposition retrieval → sanitization (retrieved text is
untrusted; instruction-like lines redacted, injection flagged) → synthesis
(LLM when configured, else extractive composer) → strict citation validation
(quote must be an exact substring of the retrieved source; failures drop the
citation, and citation-less answers become "No sufficiently verified legal
authority…") → persisted query + report. Conflicting authorities from
different courts are surfaced, never silently ranked.

## Case integration

Reports keep global and case-scoped queries apart; `case_saved_authorities`
links judgments/statutes/provisions/reports to a case without copying their
text into case evidence. Saved authorities, reports and queries are
org/case-authorized; cross-case reads 404.

## Jobs (`app/research/tasks.py`, `worker.py`)

`sync_legal_source`, `embed_legal_corpus`, fixture ingest, `integrity_check`
(checksums, dangling citations, stale vectors). Idempotent (checksum dedup),
retryable, observable; failures never replace good records.

## Frontend

`/research` (global workspace: search, grounded answer, statutes/judgments/
provisions, sources + health, transition map, recent reports),
`/research/judgments/[jid]` (metadata, source link, paragraph nav, in-text
search, issues/holding, precedent edges), `/research/reports/[rid]`
(persisted report with limitations + gaps), `/cases/[id]/research`
(case-aware queries, save-to-case, per-case history). Fixture badges wherever
`is_fixture` is set.

## What is NOT in this phase

Citation Lab verification workflow (Phase 8), Courtroom Arena (Phase 9),
final case-preparation reports (Phase 10). No live provider credentials are
configured: external search/retrieval stays honestly unavailable until an
authorized integration is wired and terms-reviewed.
