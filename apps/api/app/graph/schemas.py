"""Pydantic contracts for graph review actions."""
from pydantic import BaseModel, Field, field_validator

GRAPH_REVIEW_ACTIONS = {"accept", "reject", "correct", "needs_clarification"}


class GraphReviewIn(BaseModel):
    action: str
    corrected_label: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=2000)

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, v):
        v = str(v).lower()
        if v not in GRAPH_REVIEW_ACTIONS:
            raise ValueError(f"action must be one of {sorted(GRAPH_REVIEW_ACTIONS)}")
        return v


class GraphRegenerateIn(BaseModel):
    reason: str = Field(default="", max_length=500)
