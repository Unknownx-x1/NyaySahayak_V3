"""Phase 8 — Citation Lab.

Independent verification of legal citations across six dimensions. Reuses the
Phase 7 corpus, retrieval, providers and analysis; never duplicates them.
Deterministic checks run before any AI reasoning, and every AI assessment is
validated against retrieved text and stays reviewable.
"""
DISCLAIMER = (
    "Citation verification is an assistance tool. A VERIFIED result means the "
    "citation resolved to the stated authority in the available sources — it does "
    "not mean the legal argument will succeed. Verify before relying in proceedings."
)

DIMENSIONS = ("EXISTENCE", "IDENTITY", "SOURCE", "QUOTATION",
              "PROPOSITION", "TRACEABILITY")
