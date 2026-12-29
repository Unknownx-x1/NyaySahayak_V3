"""Citation parsing: manual fields and free-text extraction.

Extraction preserves the original text and character offsets and never rewrites
the source. Patterns cover Indian neutral citations (INSC, High Court codes),
reported citations (SCC, AIR, Cri LJ, etc.), case numbers, statutory
section/article references and paragraph references.
"""
import re

NEUTRAL_INSC = re.compile(r"\b(?P<year>\d{4})\s+INSC\s+(?P<num>\d+)\b", re.I)
NEUTRAL_HC = re.compile(
    r"\b(?P<year>\d{4})\s+(?P<code>DHC|BOM|MAS|CAL|KAR|ALL|DEL|MP|RAJ|GUJ|PAT|KER|PUN|ORI|AP|TEL)\s+(?P<num>\d+)\b", re.I)
REPORTED = re.compile(
    r"\(\s*(?P<year>\d{4})\s*\)\s*(?P<vol>\d+)?\s*(?P<rep>SCC|AIR|Cri\s*LJ|CrLJ|SCALE|JT|Suppl)\s*"
    r"(?:\(\s*(?P<part>[A-Za-z]+)\s*\))?\s*(?P<page>\d+)\b", re.I)
AIR_SC = re.compile(r"\bAIR\s+(?P<year>\d{4})\s+(?P<court>SC|[A-Z][A-Za-z.]*)\s+(?P<page>\d+)\b", re.I)
CASE_NO = re.compile(
    r"\b(?:Crl\.?\s*A\.?|Civil\s*Appeal|SLP\s*\(C\)|W\.?P\.?\s*\(C\)|CRL\.?\s*MC)\s*"
    r"No\.?\s*(?P<num>\d+)\s*(?:of|/)\s*(?P<year>\d{4})\b", re.I)
SECTION_REF = re.compile(
    r"\b[Ss]ection\s+(?P<section>\d+[A-Z]*)\s+(?:of|of\s+the)\s+(?P<act>[A-Z][\w\s&.\-()]{2,80}?)(?=[,;.\n]|$)", re.I)
ARTICLE_REF = re.compile(r"\b[Aa]rticle\s+(?P<article>\d+[A-Z]*)\s+(?:of|of\s+the)\s+(?P<const>[A-Z][\w\s&.\-()]{2,80}?)(?=[,;.\n]|$)", re.I)
PARA_REF = re.compile(r"\b[Pp]ara(?:graph)?s?\.?\s+(?P<para>\d+(?:\s*[-–]\s*\d+)?)|\u00b6\s*(?P<para2>\d+)", re.I)
VS_TITLE = re.compile(
    r"(?P<title>[A-Z][\w\s.'&\-()]{2,80}?)\s+[Vv]\.?\s+(?P<other>[A-Z][\w\s.'&\-()]{2,80})")


def normalize_manual(body: dict) -> dict:
    """Normalize a manual submission without inventing missing fields."""
    def get(k: str) -> str:
        return (body.get(k) or "").strip()
    parsed = {
        "case_title": get("case_title") or get("case_name"),
        "court": get("court"),
        "citation": get("citation") or get("neutral_citation") or get("reported_citation"),
        "neutral_citation": get("neutral_citation"),
        "reported_citation": get("reported_citation"),
        "year": get("year"),
        "case_number": get("case_number"),
        "judgment_date": get("judgment_date"),
        "paragraph_ref": get("paragraph_ref") or get("para_number"),
        "statute_title": get("statute_title") or get("act_name"),
        "act_number": get("act_number"),
        "section": get("section") or get("provision"),
    }
    # harvest structured fields out of a free-form citation string
    cit = parsed["citation"]
    if cit and not (parsed["neutral_citation"] or parsed["reported_citation"]):
        m = NEUTRAL_INSC.search(cit) or NEUTRAL_HC.search(cit)
        if m:
            parsed["neutral_citation"] = m.group(0)
            parsed["year"] = parsed["year"] or m.group("year")
        m2 = REPORTED.search(cit) or AIR_SC.search(cit)
        if m2:
            parsed["reported_citation"] = m2.group(0)
            parsed["year"] = parsed["year"] or m2.group("year")
    return {k: v for k, v in parsed.items()}


def extract_all(text: str) -> list[dict]:
    """Extract every recognizable citation with character offsets."""
    out: list[dict] = []
    seen: set[tuple[int, int]] = set()

    def add(m, kind: str, parsed: dict):
        span = (m.start(), m.end())
        if span in seen:
            return
        seen.add(span)
        out.append({"kind": kind, "matched_text": m.group(0),
                    "char_start": m.start(), "char_end": m.end(),
                    "parsed": parsed})

    for m in NEUTRAL_INSC.finditer(text):
        add(m, "judgment", {"neutral_citation": m.group(0),
                            "citation": m.group(0), "year": m.group("year")})
    for m in NEUTRAL_HC.finditer(text):
        add(m, "judgment", {"neutral_citation": m.group(0),
                            "citation": m.group(0), "year": m.group("year")})
    for m in REPORTED.finditer(text):
        add(m, "judgment", {"reported_citation": m.group(0),
                            "citation": m.group(0), "year": m.group("year")})
    for m in AIR_SC.finditer(text):
        add(m, "judgment", {"reported_citation": m.group(0),
                            "citation": m.group(0), "year": m.group("year")})
    for m in CASE_NO.finditer(text):
        add(m, "judgment", {"case_number": m.group(0)})
    for m in SECTION_REF.finditer(text):
        add(m, "statute", {"section": m.group("section"),
                           "statute_title": m.group("act").strip()})
    for m in ARTICLE_REF.finditer(text):
        add(m, "statute", {"section": "Article " + m.group("article"),
                           "statute_title": m.group("const").strip()})
    # paragraph refs attach to the nearest preceding citation in the same text
    paras = list(PARA_REF.finditer(text))
    out.sort(key=lambda e: e["char_start"])
    for pm in paras:
        para = pm.group("para") or pm.group("para2")
        host = None
        for e in reversed(out):
            if e["char_start"] < pm.start():
                host = e
                break
        if host is not None:
            host["parsed"]["paragraph_ref"] = (para or "").strip()
            host["para_char_start"] = pm.start()
            host["para_char_end"] = pm.end()
    # "A v B" titles attach similarly as candidate titles
    for m in VS_TITLE.finditer(text):
        title = f"{m.group('title').strip()} v {m.group('other').strip()}"
        if len(title) > 120:
            continue
        host = None
        for e in out:
            if e["char_start"] <= m.start() <= e["char_end"] + 200:
                host = e
                break
        if host is not None and not host["parsed"].get("case_title"):
            host["parsed"]["case_title"] = title
    out.sort(key=lambda e: e["char_start"])
    return out


def kind_of(parsed: dict, fallback: str = "judgment") -> str:
    if parsed.get("section") or parsed.get("statute_title") or parsed.get("act_number"):
        return "statute"
    if fallback in ("judgment", "statute"):
        return fallback
    return "judgment"
