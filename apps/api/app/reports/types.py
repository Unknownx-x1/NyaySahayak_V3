"""Phase 10 report types, section catalog and configuration validation.

Section keys are stable identifiers shared by the assembler, both renderers
and the frontend. Labels are plain workflow names, never legal conclusions.
"""
from __future__ import annotations

REPORT_TYPES = (
    "full_preparation",
    "evidence_only",
    "research_only",
    "citation_only",
    "arena_only",
)

# key -> (label, default-on for full report). Order is the report order.
SECTIONS: tuple[tuple[str, str, bool], ...] = (
    ("case_overview", "Case overview", True),
    ("parties", "Parties and representation", True),
    ("case_background", "Case background", True),
    ("document_inventory", "Document inventory", True),
    ("executive_summary", "Executive summary", True),
    ("extracted_facts", "Extracted facts", True),
    ("claims", "Claims and counterclaims", True),
    ("issues", "Issues for consideration", True),
    ("evidence_inventory", "Evidence inventory", True),
    ("claim_evidence_mapping", "Claim-to-evidence mapping", True),
    ("contradictions", "Potential contradictions", True),
    ("timeline", "Case timeline", True),
    ("graph_summary", "Master Case Graph summary", True),
    ("statutes", "Relevant statutes", True),
    ("judgments", "Relevant judgments", True),
    ("research_findings", "Legal research findings", True),
    ("citation_verification", "Citation verification report", True),
    ("arena_findings", "Courtroom Arena findings", True),
    ("evidence_gaps", "Evidence gaps", True),
    ("unresolved_questions", "Unresolved questions", True),
    ("further_preparation", "Further preparation recommendations", True),
    ("source_index", "Source index", True),
    ("limitations", "Limitations and disclaimers", True),
)

SECTION_KEYS = tuple(k for k, _, _ in SECTIONS)
SECTION_LABELS = {k: label for k, label, _ in SECTIONS}
TYPE_DEFAULT_SECTIONS = {
    "full_preparation": [k for k, _, d in SECTIONS if d],
    "evidence_only": ["case_overview", "document_inventory", "extracted_facts", "claims",
                      "evidence_inventory", "claim_evidence_mapping", "contradictions",
                      "evidence_gaps", "source_index", "limitations"],
    "research_only": ["case_overview", "statutes", "judgments", "research_findings",
                      "unresolved_questions", "further_preparation", "source_index", "limitations"],
    "citation_only": ["case_overview", "research_findings", "citation_verification",
                      "unresolved_questions", "source_index", "limitations"],
    "arena_only": ["case_overview", "executive_summary", "arena_findings", "evidence_gaps",
                   "unresolved_questions", "further_preparation", "source_index", "limitations"],
}

STATUS_VALUES = ("DRAFT", "QUEUED", "GENERATING", "COMPLETED", "FAILED", "CANCELLED")
VERSION_STATUS_VALUES = ("GENERATING", "COMPLETED", "FAILED", "CANCELLED")

DISCLAIMER = (
    "AI-assisted case preparation report. All facts, propositions and citations "
    "are drawn from the sources listed in the Source index with their review "
    "status; unreviewed or AI-suggested material is labelled as such and must "
    "be verified before reliance. Allegations are not findings. Simulated "
    "courtroom material, where included, is preparation aid — not a prediction "
    "of any judicial outcome. This report is not legal advice."
)

MAX_ITEMS_PER_SECTION = 200
MAX_SNAPSHOT_BYTES = 2_000_000


def normalize_config(raw: dict | None, report_type: str) -> dict:
    """Validate and fill a report configuration. Raises ValueError on misuse."""
    if report_type not in REPORT_TYPES:
        raise ValueError(f"Unknown report type '{report_type}'.")
    raw = dict(raw or {})
    sections = raw.get("sections")
    if sections is None:
        sections = list(TYPE_DEFAULT_SECTIONS[report_type])
    if not isinstance(sections, list) or not sections:
        raise ValueError("sections must be a non-empty list.")
    unknown = [s for s in sections if s not in SECTION_KEYS]
    if unknown:
        raise ValueError(f"Unknown sections: {unknown}.")
    seen, ordered = set(), []
    for s in sections:
        if s not in seen:
            seen.add(s)
            ordered.append(s)

    def _ids(key: str) -> list[str]:
        vals = raw.get(key) or []
        if not isinstance(vals, list) or any(not isinstance(v, str) for v in vals):
            raise ValueError(f"{key} must be a list of ids.")
        return list(dict.fromkeys(vals))[:500]

    include_unreviewed = raw.get("include_unreviewed", False)
    if not isinstance(include_unreviewed, bool):
        raise ValueError("include_unreviewed must be a boolean.")
    detail = raw.get("source_detail", "standard")
    if detail not in ("compact", "standard", "full"):
        raise ValueError("source_detail must be compact, standard or full.")
    date_from = raw.get("timeline_from") or ""
    date_to = raw.get("timeline_to") or ""
    if not isinstance(date_from, str) or not isinstance(date_to, str):
        raise ValueError("timeline_from/timeline_to must be date strings.")
    return {
        "sections": ordered,
        "document_ids": _ids("document_ids"),
        "claim_ids": _ids("claim_ids"),
        "research_report_ids": _ids("research_report_ids"),
        "citation_check_ids": _ids("citation_check_ids"),
        "simulation_ids": _ids("simulation_ids"),
        "timeline_from": date_from,
        "timeline_to": date_to,
        "include_unreviewed": include_unreviewed,
        "source_detail": detail,
    }
