# Phase 6 — Evidence Mapping & Case Timeline

Claim-to-evidence intelligence and chronological reconstruction. PostgreSQL
relational tables only (no graph database); deterministic builders; no LLM.
Reuses Phase 3 intel rows and cross-references Phase 5 graph node keys —
never a competing data model.

## Evidence data model (`0007_phase6_evidence_timeline`, part 1)

- `evidence_map_versions` — versioned snapshots: `case_id`,
  `version_number`, `status` (`CURRENT` | `STALE` | `GENERATING` | `FAILED` |
  `SUPERSEDED`), contributing `run_ids`/`document_ids`, counts, stats, error.
  Only one `CURRENT`/`STALE` row is live; older successes become `SUPERSEDED`;
  `FAILED` rows are retained for audit and never replace the last good snapshot.
- `evidence_links` — one claim↔evidence relationship per snapshot: stable
  `link_key` (`<REL>:claim:<id>=><kind>:<evid>`), `claim_id` + `evidence_ref_id`
  as stable string refs into immutable intel rows (no FK: intel history is
  never rewritten), `relationship_type` (SUPPORTS | CHALLENGES |
  CONTRADICTS_CANDIDATE | CONTEXTUAL | NEUTRAL | UNDETERMINED), fixed direction
  `EVIDENCE_TO_CLAIM`, `origin` (EXPLICIT | AI_SUGGESTED | HUMAN),
  `confidence`, review columns, document/page/quote provenance, a `provenance`
  JSON (claim + evidence snapshots, reason, warnings, bridge facts), and the
  Phase 5 `claim_node_key` / `evidence_node_key` for integration.
- `evidence_link_overrides` — human decisions keyed by stable
  `(case_id, link_key)`, re-applied on regeneration (review status +
  corrected relationship type).
- `evidence_manual_links` — human-identified relationships, case-scoped
  (not versioned), `ACTIVE` / `WITHDRAWN`; merged into every regenerated
  snapshot as `HUMAN` origin. Withdrawn, never deleted.

## Evidence mapping engine (`app/evidence/mapping.py`)

Deterministic rules over the latest completed extraction runs:

- **E1 explicit support**: a claim passage cites the evidence exhibit marker
  (`Exhibit P-1`) → SUPPORTS, EXPLICIT, conf 0.85, the citing passage quoted.
- **E2 verbatim**: evidence passage appears verbatim in claim text (or vice
  versa) → SUPPORTS, EXPLICIT, conf 0.8 — with a self-sentence guard: a claim
  is never linked to its own sentence when the extractor records that
  sentence as an evidence reference (that would be circular).
- **E3 party link**: evidence names a claim party → CONTEXTUAL, EXPLICIT.
- **E4 amount match**: a financial record's amount appears in relief sought →
  CONTEXTUAL, EXPLICIT, conf 0.6, with a stored warning that a recorded
  payment may satisfy rather than support the claim. Amounts never
  auto-support or auto-defeat.
- **S3/S4 fact bridges** (same document only): a DENIAL/ADMISSION fact
  overlapping the claim (≥0.40) plus evidence overlapping the fact (≥0.35) →
  CHALLENGES / SUPPORTS, AI_SUGGESTED, conf 0.5, bridge fact preserved.
  Denials never auto-contradict; suggestions stay PENDING_REVIEW.
- **S1/S2 overlap candidates**: same-document (≥0.35) or cross-document
  (≥0.45) textual overlap → CONTEXTUAL, AI_SUGGESTED. Mention is never support.
- No LLM anywhere; generation works with the provider absent. Caps: 800 links.

Coverage per claim (`coverage_for`, workflow states only): `no_evidence` |
`awaiting_review` | `partial` | `supported` | `challenged` | `conflicting` |
`insufficient`. Never a probability, score, or prediction.

## Timeline data model (`0007`, part 2)

- `timeline_versions` — same lifecycle as above, plus `event_count`,
  `conflict_count`, `undated_count`.
- `timeline_entries` — one event per snapshot: occurrence columns are verbatim
  intel copies (or human corrections): `date_as_written`, `normalized_date`,
  `date_precision`, derived `date_status` (EXACT | APPROXIMATE | UNCERTAIN |
  UNDATED) and lexicographic `sort_key` (undated `~~~~` sorts last);
  `document_date` (source `processed_at`) is stored separately and never used
  for ordering; page/quote/run/entity provenance; `related_claim_ids` /
  `related_evidence_ids` (same-document overlap ≥0.35, capped, marked
  candidates); `conflict_group_id`; Phase 5 `graph_node_key`.
- `timeline_conflicts` — potential date-conflict groups per version: both
  statements with document/page/quote, reason, PENDING_REVIEW. Flags, never
  verdicts; neither date is selected.
- `timeline_entry_overrides` — review + human date corrections keyed by
  stable `entry_key`, re-applied on regeneration. Original intel untouched.

## Timeline engine (`app/evidence/timeline.py`)

Copies events from the latest completed runs; preserves precision
(exact/month/year/range/relative/unknown → EXACT/APPROXIMATE/UNCERTAIN/
UNDATED; relative and unknown keep the original expression, no invented
normalization); sorts by occurrence key only; UNDATED entries stay listed
last. Pairwise conflict detection across documents (both normalized dates
present, different, description overlap ≥0.45). Caps: 1000 entries, 50 groups.

## API (`app/api/v1/evidence.py`, `app/api/v1/timeline.py`)

All endpoints enforce `require_case_access` (org isolation + case permission;
viewers read-only) and return the standard `{"error": …}` envelope.

Evidence: `overview` (version, stale, coverage counts, pending reviews,
manual links) · `map` (paged claims with grouped links + coverage) ·
`links` (flat relationships, type/origin/review/document/confidence filters,
≤200) · `items` (+ availability: document-in-file vs reference-only) ·
`items/{ref}` (+ linked claims) · `claims/{id}` (+ grouped links, coverage,
touching Phase 3 contradictions) · `regenerate` (worker-queued or inline;
202; 409 with no intelligence) · `POST links` (manual, validates both IDs,
409 on duplicate, materializes into CURRENT immediately) ·
`DELETE links/manual/{id}` (withdraw; history kept) ·
`PATCH links/{id}` (accept | reject | needs_clarification | correct type) ·
`versions`, `versions/{id}`.

Timeline: `overview` (version, stale, date-status/category counts) ·
`events` (search, category, entity, document, review, date-status, date
range, undated toggle, conflicts-only, asc/desc; ≤200) · `events/{id}`
(+ related claims/evidence, conflicts, source refs) · `conflicts` ·
`regenerate` · `PATCH events/{id}` (review) ·
`PATCH events/{id}/date` (validated human correction: YYYY[-MM[-DD]]) ·
`PATCH conflicts/{id}` · `versions`, `versions/{id}`.

Mutations audit-logged; review/corrections survive regeneration via
overrides; failures record FAILED without replacing the last good snapshot
(the overview keeps serving it, flagged stale).

## Stale hooks

New extraction, document (re)processing, and intel review also mark the
affected Phase 6 snapshot STALE (evidence: claims/evidence/financials/facts/
contradictions; timeline: events/facts/claims/evidence/financials).
`compute_*_stale` additionally compares snapshot `run_ids` against the latest
completed runs and any newer document/intel timestamps.

## Frontend (`cases/[id]/evidence`, `cases/[id]/timeline`)

Claim–evidence matrix (grouped SUPPORTS/CHALLENGES/contradictions/contextual
sections, unreviewed-suggestion flags), evidence-items table alternative,
detail panel with availability + provenance + review/correct actions, manual
link form; vertical timeline grouped by date bucket (exact → year → month →
relative → undated), full filter set, conflicts section, table alternative,
detail panel with occurrence/document-date separation + date-correction form.
Solid lines = explicit/human; dashed copper = AI-suggested; red = conflict
flags. Stale/failed/empty states everywhere; copper only for provenance.

## Trust rules

No epistemic promotion, no invented links, no silent merges, no verdicts on
contradictions or conflicts, no legal-truth or outcome language anywhere
(tested). Document text is rendered, never executed.
