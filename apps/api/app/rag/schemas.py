"""Pydantic I/O for case-aware RAG."""
from pydantic import BaseModel, Field


class ConversationIn(BaseModel):
    title: str = ""


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
