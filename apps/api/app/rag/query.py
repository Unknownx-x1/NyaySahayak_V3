"""Deterministic query understanding. Rules only (no LLM): classification can never
widen case authorization, and every downstream retrieval step re-applies org/case scoping."""

import re

CATEGORIES = ("FACT_LOOKUP", "PARTY_LOOKUP", "CLAIM_LOOKUP", "EVENT_LOOKUP", "EVIDENCE_LOOKUP",
              "LEGAL_REFERENCE_LOOKUP", "FINANCIAL_LOOKUP", "CONTRADICTION_LOOKUP",
              "DOCUMENT_SUMMARY", "CROSS_DOCUMENT_COMPARISON", "GENERAL_CASE_QUESTION")

_PATTERNS: list[tuple[str, str]] = [
    (r"\b(alleg\w*|claim\w*|accus\w*|plaint\b|petition\w*|averment|plead)", "FACT_LOOKUP"),
    (r"\b(admit|admitted|admission|deny|denied|denial|dispute[sd]?\b)", "FACT_LOOKUP"),
    (r"\b(relief|damages|compensation|praye[rd]|counterclaim|counter-claim|defen[cs]e\b|set-?off)", "CLAIM_LOOKUP"),
    (r"\bwho\b.*\b(party|parties|plaintiff|defendant|petitioner|respondent|accused|witness|advocate|judge)\b", "PARTY_LOOKUP"),
    (r"\b(parties|plaintiff|defendant|petitioner|respondent|appellant|complainant|witness|advocate|counsel)\b", "PARTY_LOOKUP"),
    (r"\b(when|date[sd]?|timeline|chronolog|on what date|key dates|event[sd]?|incident|happen)", "EVENT_LOOKUP"),
    (r"\b(evidenc\w*|exhibits?|annexures?|witness statements?|receipts?|contracts?|agreements?|emails?|letters?|photographs?|medical\w*|bank statements?|documentary)\b", "EVIDENCE_LOOKUP"),
    (r"\b(section|article|rule|act\b|ipc|bnss?|crpc|evidence act|sakshya|citation|judg?ment|provision|statute|law\b)", "LEGAL_REFERENCE_LOOKUP"),
    (r"\b(rs\.?|₹|inr|rupees?|lakh|crore|amount|payment|paid|due|owe|loan|sum of)\b", "FINANCIAL_LOOKUP"),
    (r"\b(inconsisten|contradic|conflict|differen[ct]|discrepan|versus| vs\.? |compare|both (say|state)|disagree)", "CONTRADICTION_LOOKUP"),
    (r"\b(summariz|summar[yi]?e|overview|gist|brief\b)", "DOCUMENT_SUMMARY"),
    (r"\b(compare|contrast)\b.*\b(across|between)\b", "CROSS_DOCUMENT_COMPARISON"),
    (r"\b(across|between)\b.*\b(documents?|statements?|versions?)\b", "CROSS_DOCUMENT_COMPARISON"),
]

_AMOUNT_RE = re.compile(r"(?:rs\.?|₹|inr)?\s*[\d,]+(?:\.\d+)?\s*(?:lakh|lac|crore)?", re.IGNORECASE)
_PROV_RE = re.compile(r"\b(section|article|rule|order)\s+[\dIVXLC]+[A-Z]?(?:\s*\(\s*\d+[^)]*\))?", re.IGNORECASE)
_DATE_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{2,4}\b", re.IGNORECASE)
_QUOTED_RE = re.compile(r'"([^"]{3,200})"')
_PAGE_RE = re.compile(r"\b(?:pages?|p\.?|pg\.?)\s*(\d{1,4})", re.IGNORECASE)


PRIORITY = {"CONTRADICTION_LOOKUP": 100, "CROSS_DOCUMENT_COMPARISON": 90,
               "DOCUMENT_SUMMARY": 80, "EVIDENCE_LOOKUP": 70, "LEGAL_REFERENCE_LOOKUP": 60,
               "FINANCIAL_LOOKUP": 50, "CLAIM_LOOKUP": 40, "EVENT_LOOKUP": 30,
               "FACT_LOOKUP": 20, "PARTY_LOOKUP": 10}


def classify(question: str) -> dict:
    """Returns {category, phrases, amounts, provisions, dates, pages, question}.
    Ties break toward the more specific intent (contradiction > evidence > claim > fact > party)."""
    q = (question or "").strip()
    ql = q.lower()
    scores: dict[str, int] = {}
    for pat, cat in _PATTERNS:
        if re.search(pat, ql):
            scores[cat] = scores.get(cat, 0) + 1
    category = max(scores, key=lambda c: (scores[c], PRIORITY.get(c, 0))) if scores else "GENERAL_CASE_QUESTION"
    if category == "DOCUMENT_SUMMARY" and re.search(r"\b(all|whole|entire)\s+(case|file|record)\b", ql):
        category = "DOCUMENT_SUMMARY"
    return {
        "category": category,
        "phrases": _QUOTED_RE.findall(q),
        "amounts": [m.group(0).strip() for m in _AMOUNT_RE.finditer(q) if any(ch.isdigit() for ch in m.group(0))][:5],
        "provisions": [m.group(0).strip() for m in _PROV_RE.finditer(q)][:5],
        "dates": [m.group(0).strip() for m in _DATE_RE.finditer(q)][:5],
        "pages": [int(m.group(1)) for m in _PAGE_RE.finditer(q)][:5],
        "question": q,
    }
