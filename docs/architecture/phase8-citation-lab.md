# Phase 8 — Citation Lab

Independent six-dimension verification of legal citations against the Phase 7
corpus. Verification, not formatting: no invented authorities, no silent
citation substitution, no quality score.

## Six dimensions (independent results, independent evidence)

| Dimension | Key outcomes | Method |
|---|---|---|
| EXISTENCE | VERIFIED / NOT_FOUND / AMBIGUOUS / SOURCE_UNAVAILABLE | Phase 7 corpus lookup; NOT_FOUND is never a fabrication finding |
| IDENTITY | MATCHED / MISMATCH_FOUND / NOT_EVALUATED | Field-by-field compare; generic citation matches EITHER recorded citation; structured mismatch rows + suggested correction (display only) |
| SOURCE | AUTHORITATIVE / SECONDARY_SOURCE / FIXTURE_LABELLED / UNVERIFIED_SOURCE / SOURCE_UNAVAILABLE | Registry provenance: official issuer vs discovery-only vs fixture; URL, record id, checksum, licensing frozen |
| QUOTATION | EXACT_MATCH / PARTIAL_MATCH / MISMATCH / NOT_FOUND / UNABLE_TO_VERIFY | Tiered compare: verbatim → whitespace/glyph → ellipsis-aware containment → punctuation/case; word diffs; modal/negation/condition/exception/number changes always material |
| PROPOSITION | SUPPORTS / PARTIALLY_SUPPORTS / DOES_NOT_SUPPORT / CONTRADICTS / CONTEXT_DEPENDENT / INSUFFICIENT_SOURCE / REQUIRES_HUMAN_REVIEW | Deterministic overlap + origin + qualifier/contradiction screens; optional LLM refinement, strictly validated (verbatim quotes, guardrails against upgrading argument/contradiction to SUPPORTS); holding vs observation vs party argument preserved |
| TRACEABILITY | FULLY_TRACEABLE / PARTIALLY_TRACEABLE / SOURCE_LINK_ONLY / NOT_TRACEABLE | Paragraph resolution against frozen snapshot; paragraph numbers never invented |

## Overall status (explicit rules, `app/citation/verify.py::aggregate`)

INSUFFICIENT_SOURCE (not found / nothing to assess against) → AMBIGUOUS →
SOURCE_UNAVAILABLE → FAILED_VERIFICATION (identity mismatch, quotation
mismatch, no-support/contradiction) → PENDING_REVIEW → PARTIALLY_VERIFIED
(partial match/support, partial traceability, secondary source) →
VERIFIED_WITH_LIMITATIONS (fixture-backed) → VERIFIED. Five passes plus one
critical failure can never average out to VERIFIED. A VERIFIED result means
the citation resolved — never that the argument will succeed.

## Pipeline

Manual / text / document / report ingestion → citation parsing (regexes for
INSC, High Court codes, SCC/AIR/Cri LJ, case numbers, sections, articles,
paragraphs; offsets preserved) → authority resolution (exact + candidates,
ambiguity surfaced, no auto-substitution) → snapshot freeze (judgment +
paragraphs / statute + provisions + source + checksums) → six dimensions,
each contained on failure → aggregation → persisted version.

## Reruns, review, history

Dimension reruns append new rows under a new version; untouched dimensions
carry forward labelled (never as fresh runs). Human review (accept / reject /
correct / needs research) appends `citation_review_decisions` with reviewer,
note and timestamp; automated rows are never edited. Snapshots make history
immune to later corpus changes. All mutations audited; viewers read-only.

## Case and research integration

Checks link to cases and research reports; document checks reuse Phase 2
pages and Phase 3 legal references without duplicating documents. Saving a
resolved authority reuses `case_saved_authorities` with the check status
attached and an explicit not-endorsement warning. Passing existence never
marks a claim supported — dimensions stay distinct. Case research pages list
their checks with deep links.

## Security

Retrieved text is untrusted: deterministic-first assessment, instruction
redaction upstream, verbatim-substring validation, no tool execution from
content. Fixtures are labelled at every layer (check flag, dimension
outcome, UI badge).

## Boundaries

Citation Lab does not rewrite Phase 7, duplicate the corpus, score citation
quality, or declare legal correctness. Courtroom Arena and final reports are
out of scope. Live verification today means fixture-backed records; real
authorities verify through the same pipeline once ingested from authorized
sources.
