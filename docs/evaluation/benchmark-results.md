# Benchmark results — Phase 11 evaluation

Command: `python scripts/eval_benchmark.py` (from repo root, venv active).
Hermetic: fresh SQLite + throwaway local storage under `scripts/.eval-storage`;
no network, no provider keys.

## Latest observed run — 2026-12-30

`EVAL: 39/39 checks passed`. Breakdown:

- Extraction (9): parties recall + similar-name distinction, fact recall (15),
  quote+page, claims (2), events (5), evidence (4), financials (2),
  contradiction candidates (2), ALLEGATION labelling (3).
- RAG (6): answerable grounded (4 citations), page provenance, quote-exact,
  unanswerable → `insufficient_evidence=true`, injection treated as content,
  cross-case isolation (sealed token never cited).
- Research (3): retrieves, fixture-labelled, unsupported refused/limited.
- Citation Lab (6): existence VERIFIED, exact match, altered-word partial,
  negation → INSUFFICIENT_SOURCE, PARTIALLY_TRACEABLE, no-fabrication
  aggregation (`FAILED_VERIFICATION`, never VERIFIED).
- Graph/evidence/timeline (4): 35 nodes / 42 edges with provenance, review
  preserved, explicit-vs-AI links, 5 timeline entries with original expressions.
- Arena (5): COMPLETED, role separation, judge neutrality, hypothetical
  labelling, injection containment, 14 refs resolved.
- Reports/staleness, tenant isolation, and prompt-injection checks are covered
  by the suites below.

## Regression suites (same environment)

- Backend `pytest apps/api/tests` — **BLOCKED**: every HTTP-based test fails
  with `PermissionError WinError 10013` because this sandbox denies socket
  binds (including `httpx` TestClient internals). Direct-call harnesses cover
  the same paths and pass: Phase 9 arena, Phase 10 reports, extraction
  retry-idempotency probe (`RETRY-IDEMPOTENT-OK`), and this benchmark.
- `ruff check` — passes. Web `vitest`, `tsc --noEmit`, `next build` — pass.

## What this does NOT claim

These are synthetic-fixture behavior checks. They do not measure real-world
legal accuracy, do not validate the pgvector/FTS paths (need PostgreSQL), and
do not replace the Dockerized end-to-end run in
`docs/operations/deployment.md`.
