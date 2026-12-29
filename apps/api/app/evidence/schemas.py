"""Pydantic contracts for Phase 6 review, manual links, date correction, regeneration."""
import re

from pydantic import BaseModel, Field, field_validator

from app.db.models import EVIDENCE_LINK_TYPES

REVIEW_ACTIONS = {"accept", "reject", "correct", "needs_clarification"}
NORMALIZED_DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
PRECISIONS = {"exact", "month", "year", "range", "relative", "unknown"}


class EvidenceReviewIn(BaseModel):
    action: str
    relationship_type: str = Field(default="", max_length=30)
    note: str = Field(default="", max_length=2000)

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, v):
        v = str(v).lower()
        if v not in REVIEW_ACTIONS:
            raise ValueError(f"action must be one of {sorted(REVIEW_ACTIONS)}")
        return v

    @field_validator("relationship_type", mode="before")
    @classmethod
    def _rel(cls, v):
        v = str(v or "").upper()
        if v and v not in EVIDENCE_LINK_TYPES:
            raise ValueError(f"relationship_type must be one of {sorted(EVIDENCE_LINK_TYPES)}")
        return v


class EvidenceManualLinkIn(BaseModel):
    claim_id: str = Field(min_length=1, max_length=36)
    evidence_ref_id: str = Field(min_length=1, max_length=36)
    evidence_kind: str = Field(default="evidence", max_length=20)
    relationship_type: str = Field(default="SUPPORTS", max_length=30)
    note: str = Field(default="", max_length=2000)

    @field_validator("relationship_type", mode="before")
    @classmethod
    def _rel(cls, v):
        v = str(v or "SUPPORTS").upper()
        if v not in EVIDENCE_LINK_TYPES:
            raise ValueError(f"relationship_type must be one of {sorted(EVIDENCE_LINK_TYPES)}")
        return v

    @field_validator("evidence_kind", mode="before")
    @classmethod
    def _kind(cls, v):
        v = str(v or "evidence").lower()
        if v not in ("evidence", "financial"):
            raise ValueError("evidence_kind must be 'evidence' or 'financial'")
        return v


class EvidenceRegenerateIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class TimelineReviewIn(BaseModel):
    action: str
    note: str = Field(default="", max_length=2000)

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, v):
        v = str(v).lower()
        if v not in REVIEW_ACTIONS:
            raise ValueError(f"action must be one of {sorted(REVIEW_ACTIONS)}")
        return v


class TimelineDateCorrectIn(BaseModel):
    date_as_written: str = Field(min_length=1, max_length=200)
    normalized_date: str | None = Field(default=None, max_length=20)
    date_precision: str = Field(default="unknown", max_length=20)
    note: str = Field(default="", max_length=2000)

    @field_validator("date_precision", mode="before")
    @classmethod
    def _prec(cls, v):
        v = str(v or "unknown").lower()
        if v not in PRECISIONS:
            raise ValueError(f"date_precision must be one of {sorted(PRECISIONS)}")
        return v

    @field_validator("normalized_date", mode="before")
    @classmethod
    def _norm(cls, v):
        if v is None or v == "":
            return None
        v = str(v).strip()
        if not NORMALIZED_DATE_RE.match(v):
            raise ValueError("normalized_date must look like YYYY, YYYY-MM or YYYY-MM-DD")
        return v


class TimelineRegenerateIn(BaseModel):
    reason: str = Field(default="", max_length=500)


def date_status_for(precision: str, normalized: str | None, as_written: str) -> str:
    """Map intel precision to a display status. Never upgrades uncertainty."""
    if not (as_written or "").strip() and not normalized:
        return "UNDATED"
    if precision == "exact" and normalized:
        return "EXACT"
    if precision in ("month", "year", "range"):
        return "APPROXIMATE"
    return "UNCERTAIN"


def sort_key_for(normalized: str | None) -> str:
    """Lexicographically sortable key; undated entries sort last ('~~~~')."""
    if not normalized:
        return "~~~~"
    n = normalized.strip()
    if len(n) == 4:
        return n + "-00-00"
    if len(n) == 7:
        return n + "-00"
    return (n + " " * 10)[:10]


def coverage_for(links: list) -> str:
    """Workflow coverage state for one claim's links. Never a legal judgment."""
    if not links:
        return "no_evidence"
    supports = [lnk for lnk in links if lnk["relationship_type"] == "SUPPORTS"
                and (lnk["origin"] in ("EXPLICIT", "HUMAN") or lnk["review_status"] in ("ACCEPTED", "CORRECTED"))]
    challenges = [lnk for lnk in links if lnk["relationship_type"] in ("CHALLENGES", "CONTRADICTS_CANDIDATE")
                  and (lnk["origin"] in ("EXPLICIT", "HUMAN") or lnk["review_status"] in ("ACCEPTED", "CORRECTED"))]
    if supports and challenges:
        return "conflicting"
    if challenges:
        return "challenged"
    if supports:
        return "supported"
    pending = [lnk for lnk in links if lnk["review_status"] in ("PENDING_REVIEW", "NEEDS_CLARIFICATION")]
    if pending and any(lnk["relationship_type"] in ("SUPPORTS", "CHALLENGES", "CONTRADICTS_CANDIDATE") for lnk in pending):
        return "awaiting_review"
    if links and all(lnk["review_status"] == "REJECTED" for lnk in links):
        return "insufficient"
    contextual = [lnk for lnk in links if lnk["relationship_type"] in ("CONTEXTUAL", "NEUTRAL", "UNDETERMINED")]
    if contextual:
        return "partial"
    return "awaiting_review"


def coverage_label(state: str) -> str:
    return {
        "no_evidence": "No identified evidence",
        "awaiting_review": "Awaiting review",
        "partial": "Partially mapped",
        "supported": "Supporting material identified",
        "challenged": "Potentially challenged",
        "conflicting": "Conflicting material identified",
        "insufficient": "Insufficient information",
    }.get(state, state)
