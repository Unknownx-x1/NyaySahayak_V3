# Phase 5 — Master Case Graph

A case-specific, versioned knowledge graph over Phase 3 intelligence. PostgreSQL
relational tables only (no Neo4j); deterministic builder; no LLM required.

## Data model (`0006_phase5_graph`)

- `graph_versions` — one row per snapshot: `case_id`, `version_number`,
  `status` (`CURRENT` | `STALE` | `GENERATING` | `FAILED` | `SUPERSEDED`),
  `run_ids` + `document_ids` contributing to the snapshot, counts, stats, error.
  Only one `CURRENT`/`STALE` row is live; older successes become `SUPERSEDED`;
  `FAILED` rows are retained for audit and never replace the last good snapshot.
- `graph_nodes` — snapshot nodes: `node_type` (9 types), stable `node_key`
  (`<TYPE>:<source>:<id>`, entities merge on exact normalized name),
  `label`, `source_kind`/`source_id`, `document_id`, `page_number`,
  `quote_text`, `extraction_run_id`, `origin` (`EXPLICIT` | `AI_INFERRED`),
  `confidence`, `review_status`, `epistemic` (facts), `meta` JSON.
- `graph_edges` — snapshot edges: 17 typed relations, stable `edge_key`
  (`<TYPE>:<source_key>=><target_key>`), endpoint FKs to the same version's
  nodes, `origin`, `confidence`, `review_status`, document/page/quote, and a
  `provenance` JSON (source record ids, both statements + reason for
  contradiction candidates, warnings).
- `graph_review_overrides` — human decisions keyed by `(case_id, node|edge,
  stable key)`, re-applied on every regeneration so review survives rebuilds.

Entity nodes resolve their page/quote from `entity_mentions` (entity rows carry
no page themselves). A company suffix (`Pvt Ltd`, `M/s`, …) always maps to
`ORGANIZATION`; bare role words ("the plaintiff") are never person nodes.

## Builder (`app/graph/build.py`)

Deterministic mapping, no LLM:

- `DOCUMENT` nodes anchor each document; `CONTAINS`/`INVOLVES`/`CITES` link
  items to their document with the item's own quote as evidence.
- Facts keep their Phase 3 epistemic on the node and on `ALLEGES`/`ADMITS`/
  `DENIES` edges. `ALLEGES` without attribution requires the name in the fact
  sentence itself; unattributed allegations keep only their `CONTAINS` link.
- `CLAIMED_BY` matches claimant names; `PARTICIPATED_IN` requires the name in
  the event sentence (never same-document inference); financial
  `payment_status` is copied verbatim, never upgraded to paid.
- `CONTRADICTS_CANDIDATE` mirrors Phase 3 candidates between the closest
  matching FACT nodes (fallback: document-to-document), flagged
  `PENDING_REVIEW` with both passages and a review-required warning.
- `POSSIBLE_MATCH` (`AI_INFERRED`) links same-first-token near-duplicate
  entity nodes; the nodes are never merged.
- Integrity: endpoints must exist in the same version, no self-links, bounded
  output (`MAX_NODES` 600 / `MAX_EDGES` 1500).

Staleness: `mark_stale` (called after extraction, document (re)processing, and
intel review) flips `CURRENT` → `STALE`; `compute_stale` also compares the
snapshot's `run_ids` against the latest completed runs and any newer
document/intel `updated_at`. Regeneration is idempotent (same run set + healthy
snapshot → `reused: true`) and preserves the last good snapshot on failure.

## API (`app/api/v1/graph.py`)

All endpoints enforce `require_case_access` (org isolation + case permission;
viewers read-only) and return the standard `{"error": …}` envelope.

- `GET /cases/{id}/graph` — version, stale flag, type counts, documents.
- `POST /cases/{id}/graph/regenerate` — worker-queued when the broker is up,
  inline otherwise; `202` with `{version, queued, reused}`; `409` with no
  intelligence.
- `GET /cases/{id}/graph/versions`, `GET …/versions/{vid}`.
- `GET …/graph/nodes` / `…/graph/edges` — filters: type, origin,
  review_status, document, `min_confidence`, `q` (nodes); paginated (≤200).
- `GET …/graph/nodes/{nid}` (+ its edges), `GET …/graph/edges/{eid}`
  (+ endpoints), `GET …/nodes/{nid}/neighborhood?depth=1..3&limit=`.
- `PATCH …/nodes/{nid}` / `…/edges/{eid}` — `accept` | `reject` |
  `needs_clarification` | `correct` (nodes: corrected label; edges: recorded
  note). Every action writes an audit log entry and a surviving override.

## Frontend (`cases/[id]/graph`)

Canvas (custom SVG, no new dependency) + list-view alternative with the same
filters, search, provenance and review actions. Deterministic column layout.
Solid lines = explicit quotes; dashed copper = inferred; red dashed =
contradiction candidates (review flags). Stale banner + regenerate action;
snapshot picker; failed-state notice preserving the last good snapshot.
Empty state guides to extraction first.

## Trust rules

No epistemic promotion, no invented endpoints, no silent merges, no verdicts on
contradictions, document text treated as untrusted content (rendered, never
executed). See `docs/architecture/phase3-intelligence.md` for the shared
provenance contract.
