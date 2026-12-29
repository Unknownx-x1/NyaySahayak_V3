"""Pydantic contracts for LLM structured output and human review input.

All LLM output is validated here first, then provenance-validated against real pages
in orchestrate.py. Anything that fails validation never reaches the database.
"""
from pydantic import BaseModel, Field, field_validator

EPISTEMIC = {"ALLEGATION", "ADMISSION", "DENIAL", "DOCUMENTARY_STATEMENT", "DISPUTED", "AI_INFERENCE", "UNKNOWN"}
REVIEW_ACTIONS = {"accept", "reject", "correct"}
REVIEWABLE_FIELDS = {"entities": {"name_as_written", "category", "roles"},
                     "facts": {"statement_text", "fact_category", "epistemic", "attributed_to"},
                     "claims": {"title", "description", "claimant", "opposing_party", "claim_kind", "relief_requested"},
                     "events": {"description", "event_category", "date_as_written", "normalized_date", "date_precision"},
                     "legal_references": {"act_name", "provision", "subsection", "article_rule", "case_name", "citation_string"},
                     "evidence": {"description", "evidence_type", "exhibit_ref", "related_party", "evidence_presence"},
                     "financials": {"amount_text", "amount_value", "fin_category", "payer", "payee", "payment_status"},
                     "contradictions": {"reason"}}


def _clamp_conf(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, f))


class LLMItem(BaseModel):
    page_number: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=4000)
    confidence: float = 0.6

    _conf = field_validator("confidence", mode="before")(_clamp_conf)


class LLMEntity(LLMItem):
    name: str = Field(min_length=1, max_length=300)
    category: str = "other"
    roles: list[str] = []


class LLMFact(LLMItem):
    statement: str = Field(min_length=1, max_length=4000)
    epistemic: str = "UNKNOWN"
    attributed_to: str = ""

    @field_validator("epistemic", mode="before")
    @classmethod
    def _epi(cls, v):
        return v if v in EPISTEMIC else "UNKNOWN"


class LLMClaim(LLMItem):
    title: str = ""
    description: str = ""
    claimant: str = ""
    opposing_party: str = ""
    claim_kind: str = "main"
    relief_requested: str = ""


class LLMEvent(LLMItem):
    description: str = ""
    date_as_written: str = ""
    normalized_date: str | None = None
    date_precision: str = "unknown"


class LLMLegalRef(LLMItem):
    act_name: str = ""
    provision: str = ""
    subsection: str = ""
    article_rule: str = ""
    case_name: str = ""
    citation_string: str = ""
    exact_text: str = ""


class LLMEvidence(LLMItem):
    description: str = ""
    evidence_type: str = "other"
    exhibit_ref: str = ""
    related_party: str = ""


class LLMFinancial(LLMItem):
    amount_text: str = ""
    amount_value: float | None = None
    fin_category: str = "other"
    payer: str = ""
    payee: str = ""
    payment_status: str = "unknown"


class LLMExtraction(BaseModel):
    """Top-level contract for one provider call over a page chunk."""
    model_config = {"extra": "ignore"}
    entities: list[LLMEntity] = []
    facts: list[LLMFact] = []
    claims: list[LLMClaim] = []
    events: list[LLMEvent] = []
    legal_references: list[LLMLegalRef] = []
    evidence: list[LLMEvidence] = []
    financials: list[LLMFinancial] = []


class ReviewIn(BaseModel):
    action: str
    corrected_field: str = ""
    corrected_text: str = ""
    note: str = Field(default="", max_length=2000)

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, v):
        v = str(v).lower()
        if v not in REVIEW_ACTIONS:
            raise ValueError(f"action must be one of {sorted(REVIEW_ACTIONS)}")
        return v
