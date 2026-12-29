"""Phase 10 — unified case workspace data + case preparation reports.

Reports are generated from a frozen, provenance-labelled snapshot of the
case's existing intelligence (Phases 1-9). No new facts are invented during
rendering; both PDF and DOCX consume the same content blocks.
"""
from app.reports.types import DISCLAIMER

__all__ = ["DISCLAIMER"]
