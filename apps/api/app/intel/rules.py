"""Deterministic extraction baseline. Always runs; every output is traceable to page text.

Honesty rules enforced here:
- No epistemic promotion: allegations stay allegations; only explicit admit/deny cues change status.
- No provision mapping: statutes are captured exactly as written (IPC stays IPC, never mapped to BNS).
- No payment inference: amounts record payment_status=unknown unless explicitly stated.
- No counterclaim inference: denials never become counterclaims.
- Quotes are verbatim slices of page text, never paraphrases.
"""
import re
from datetime import datetime

ENGINE = "rules_v1"
MAX_FACTS_PER_PAGE = 40
MAX_ITEMS_PER_KIND = 200

DOC_TYPES = ["plaint", "written_statement", "replication", "petition", "counter_affidavit", "affidavit",
             "application", "order", "judgment", "contract", "agreement", "legal_notice", "police_complaint",
             "fir", "charge_sheet", "evidence_document", "witness_statement", "medical_report",
             "financial_statement", "correspondence", "other"]
_TYPE_SIGNALS = [
    ("fir", ["first information report", "f.i.r", "fir no", "police station", "u/s ", "under section"], 0.8),
    ("charge_sheet", ["charge sheet", "challan", "chargesheet"], 0.85),
    ("plaint", ["plaint", "plaintiff", "suit for", "prayer"], 0.7),
    ("written_statement", ["written statement", "defendant"], 0.7),
    ("judgment", ["judgment", "judgement", "jUDGMENT".lower(), "appeal is allowed", "appeal is dismissed"], 0.75),
    ("order", ["order sheet", "heard learned counsel", "list the matter", "adjourned"], 0.65),
    ("affidavit", ["affidavit", "deponent", "solemnly affirm"], 0.8),
    ("counter_affidavit", ["counter affidavit", "counter-affidavit"], 0.85),
    ("legal_notice", ["legal notice", "notice under section", "demand notice"], 0.75),
    ("contract", ["this agreement is made", "hereinafter referred to as"], 0.65),
    ("agreement", ["memorandum of understanding", "mou", "settlement agreement"], 0.7),
    ("witness_statement", ["statement of witness", "pw-", "dw-", "examined as"], 0.75),
    ("medical_report", ["medical report", "mlc no", "injury report", "post mortem"], 0.8),
    ("financial_statement", ["bank statement", "account statement", "balance sheet", "ledger"], 0.75),
    ("application", ["application under", "i.a. no", "interim application"], 0.7),
    ("petition", ["petition", "petitioner", "writ petition"], 0.65),
    ("police_complaint", ["complaint to the police", "sho,", "station house officer"], 0.7),
    ("replication", ["replication", "rejoinder"], 0.8),
    ("evidence_document", ["exhibit", "annexure", "document marked"], 0.6),
    ("correspondence", ["dear sir", "dear madam", "yours faithfully", "subject:"], 0.6),
]
_FILENAME_HINTS = {"plaint": "plaint", "writtenstatement": "written_statement", "ws": None, "affidavit": "affidavit",
                   "fir": "fir", "judgment": "judgment", "judgement": "judgment", "order": "order", "notice": "legal_notice",
                   "contract": "contract", "agreement": "agreement", "petition": "petition", "complaint": "police_complaint"}

OPERATIVE_CUES = ("held", "directed", "ordered", "decreed", "dismissed", "allowed", "convicted", "acquitted",
                  "sentenced", "decree", "hereby")
ALLEGATION_CUES = ("alleg", "contend", "submit", "aver", "claim", "assert", "plead", "state that", "states that")
ADMIT_CUES = ("admit", "acknowledge", "concede", "do not dispute")
DENY_CUES = ("den", "dispute", "refute", "traverse", "false", "baseless", "incorrect")
PRAYER_WORDS = ("pray", "relief", "decree be passed", "kindly grant", "pass a decree", "award")

ROLE_WORDS = {"plaintiff": "plaintiff", "petitioner": "petitioner", "defendant": "defendant",
              "respondent": "respondent", "appellant": "appellant", "accused": "accused",
              "complainant": "complainant", "witness": "witness", "deponent": "witness"}
FACT_CATEGORY_CUES = {"payment": ("paid", "payment", "remit", "transfer", "cheque", "demand draft"),
                      "agreement": ("agreement", "contract", "mou", "settlement", "executed"),
                      "communication": ("letter", "email", "notice", "informed", "telephonic", "message"),
                      "possession": ("possession", "occupied", "vacated", "premises"),
                      "ownership": ("owner", "title", "sale deed", "mutation"),
                      "injury": ("injury", "injured", "hurt", "hospital", "wound"),
                      "employment": ("employed", "salary", "terminated", "service"),
                      "delivery": ("delivered", "dispatch", "received goods", "consignment"),
                      "breach": ("breach", "violated", "default", "failed to"),
                      "notice": ("notice", "served", "sent notice"),
                      "procedural": ("filed", "hearing", "adjourned", "listed", "summons", "cognizance", "bail"),
                      "admission": ADMIT_CUES, "denial": DENY_CUES}
EVENT_CATEGORY_CUES = {"filing": ("filed", "instituted", "presented"), "hearing": ("hearing", "listed", "adjourned"),
                       "payment": ("paid", "received", "receiv", "deposited"), "communication": ("sent", "served", "issued", "wrote"),
                       "incident": ("incident", "occurred", "assault", "accident", "theft"),
                       "delivery": ("deliver", "dispatch", "consignment"),
                       "procedural": ("order", "summon", "warrant", "bail", "charge", "cognizance", "began"),
                       "agreement": ("executed", "signed", "registered")}
EVIDENCE_TYPE_CUES = {"email": ("email", "e-mail", "mail dated"), "letter": ("letter dated", "letter no"),
                      "contract": ("agreement", "contract", "mou"),
                      "receipt": ("receipt", "acknowledgement of payment"),
                      "photograph": ("photograph", "photo", "picture"),
                      "video": ("video", "cctv", "recording"),
                      "audio": ("audio", "voice recording", "call recording"),
                      "medical_record": ("medical", "mlc", "post mortem", "discharge summary"),
                      "bank_statement": ("bank statement", "account statement", "passbook", "ledger"),
                      "witness_statement": ("statement of", "pw-", "dw-", "deposition"),
                      "cheque": ("cheque", "check no", "demand draft"),
                      "court_order": ("order dated", "judgment", "decree")}
FIN_CATEGORY_CUES = {"loan": ("loan", "borrowed", "advance"), "rent": ("rent", "lease"),
                     "damages": ("damages", "compensation"), "fees": ("fee", "charges", "professional"),
                     "salary": ("salary", "wages", "remuneration"), "maintenance": ("maintenance", "alimony"),
                     "fine": ("fine", "penalty"), "costs": ("costs", "court fee"),
                     "sale": ("sale consideration", "purchase price"), "debt": ("debt", "liability", "outstanding")}

ACT_NAMES = ["Negotiable Instruments Act", "Indian Penal Code", "IPC", "Bharatiya Nyaya Sanhita", "BNS",
             "Code of Criminal Procedure", "CrPC", "Cr.P.C", "Bharatiya Nagarik Suraksha Sanhita", "BNSS",
             "Indian Evidence Act", "Bharatiya Sakshya Adhiniyam", "BSA", "Code of Civil Procedure", "CPC",
             "C.P.C", "Constitution of India", "Indian Contract Act", "Transfer of Property Act",
             "Hindu Marriage Act", "Protection of Women from Domestic Violence Act", "Arbitration and Conciliation Act",
             "Consumer Protection Act", "Income Tax Act", "Companies Act", "Motor Vehicles Act",
             "Prevention of Corruption Act", "NDPS Act", "Arms Act", "Dowry Prohibition Act"]
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
NUMBER_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
                "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
                "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
MAGNITUDES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lac": 100000, "crore": 10000000}

_ABBR = ["Mr", "Mrs", "Ms", "Miss", "Dr", "M/s", "S", "D", "W", "R", "No", "Rs", "Sec", "Art", "vs", "Ex",
         "Annex", "Pvt", "Ltd", "No", "Cl", "Ors", "Anr", "Sd", "Adv", "J", "Hon'ble"]


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def split_sentences(text: str) -> list[str]:
    """Naive splitter that protects common legal abbreviations from false splits."""
    protected = text
    for a in _ABBR:
        protected = re.sub(rf"\b{re.escape(a)}\.", a + "<DOT>", protected)
    parts = re.split(r"(?<=[.!?;:])\s+(?=[A-Z0-9\"'(])", protected)
    out = []
    for p in parts:
        s = normalize_ws(p.replace("<DOT>", "."))
        if len(s) >= 3:
            out.append(s)
    return out


def _find_spans(page_text: str, sentence: str, start_from: int = 0) -> tuple[int | None, int | None]:
    i = page_text.find(sentence, start_from)
    if i < 0:
        i = normalize_ws(page_text).find(normalize_ws(sentence))
        if i < 0:
            return None, None
    return i, i + len(sentence)


def normalize_name(name: str) -> str:
    n = normalize_ws(name)
    n = re.sub(r"^(mr|mrs|ms|miss|dr|shri|smt|kum|m/s)\.?\s+", "", n, flags=re.IGNORECASE)
    n = re.sub(r"\s+(pvt\.?\s*ltd\.?|ltd\.?|llp|llc|inc\.?|& sons|and sons)$", "", n, flags=re.IGNORECASE)
    return normalize_ws(n).lower()


def clean_person_name(name: str) -> str:
    """Trim relation/address tails so 'Ramesh Kumar S/o Suresh Kumar' resolves to the person, not the lineage."""
    n = normalize_ws(name)
    n = re.split(r"\s+[SDW]/o\s+", n)[0]
    n = re.split(r",?\s+R/o\s+", n)[0]
    n = re.split(r",\s*(?:aged|s/o|d/o|w/o|r/o|resident|address)\b", n, flags=re.IGNORECASE)[0]
    n = re.split(r"\s+alias\s+", n, flags=re.IGNORECASE)[0]
    return normalize_ws(n)[:300]


def classify_document(filename: str, user_category: str, full_text: str) -> dict:
    """Suggestion only — never overrides the stored user_category (returned alongside for audit)."""
    text = full_text.lower()[:20000]
    scored = []
    for dtype, cues, weight in _TYPE_SIGNALS:
        hits = sum(1 for c in cues if c in text)
        if hits:
            scored.append((dtype, min(0.5 + 0.1 * hits, 0.92) * weight + 0.08 * hits, [c for c in cues if c in text][:3]))
    fname = re.sub(r"[^a-z]", "", (filename or "").lower())
    for hint, dtype in _FILENAME_HINTS.items():
        if dtype and hint in fname:
            scored.append((dtype, 0.55, [f"filename:{hint}"]))
    if not scored:
        return {"predicted_type": "other", "confidence": 0.4, "method": ENGINE, "rationale": "No type signals found."}
    scored.sort(key=lambda x: -x[1])
    best = scored[0]
    return {"predicted_type": best[0], "confidence": round(min(best[1], 0.92), 2), "method": ENGINE,
            "rationale": f"Matched signals: {', '.join(best[2])}"}


_PERSON_RE = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Shri|Smt|Kum)\.?\s+([A-Z][A-Za-z.]+(?:\s+(?:[A-Z][A-Za-z.]+|alias|s\/o|d\/o|w\/o)){0,4})")
_COMPANY_RE = re.compile(r"\bM/s\s+([A-Z][A-Za-z0-9.&'()\- ]+?)\s*,?\s+(Pvt\.?\s*Ltd\.?|Ltd\.?|LLP|LLC|Inc\.?)")
_RELATION_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})\s*,?\s+([SDW]\/o)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})")
_ROLELINE_RE = re.compile(r"(?im)^\s*(plaintiff|petitioner|defendant|respondent|appellant|accused|complainant)s?\s*(?:no\.\s*\d+)?\s*[:\-]?\s*([A-Z][^\n:]{2,90}?)\s*$")
_ADVOCATE_RE = re.compile(r"(?i)(?:advocate|counsel)\s+(?:for|appearing\s+for|on\s+behalf\s+of)\s+([^\n,;]{3,80})")
_JUDGE_RE = re.compile(r"\b(?:Hon'ble\s+)?(?:Mr\.?\s+|Ms\.?\s+)?Justice\s+([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})")
_WITNESS_RE = re.compile(r"\b([PC]W-?\d+)\b")
_COURT_RE = re.compile(r"(?i)\b((?:Supreme Court of India|High Court of [A-Z][a-z]+(?:\s+at\s+[A-Z][a-z]+)?|[A-Z][a-z]+\s+(?:District|Sessions|Civil|Family|Labour|Consumer) Court|National Green Tribunal|Central Administrative Tribunal))\b")


def extract_entities(pages: list[tuple[int, str]]) -> tuple[list[dict], list[dict]]:
    """Returns (entities, mentions). Merges only exact normalized matches within this document."""
    by_norm: dict[str, dict] = {}
    mentions: list[dict] = []

    def add(name: str, category: str, roles: list[str], page_no: int, quote: str, conf: float, alias_of: str = ""):
        norm = normalize_name(name)
        if not norm or len(norm) < 2:
            return
        ent = by_norm.get(norm)
        if ent is None:
            ent = {"name_as_written": normalize_ws(name)[:300], "normalized_name": norm, "category": category,
                   "roles": [], "aliases": [], "confidence": conf, "_pages": set(), "_count": 0}
            by_norm[norm] = ent
        for r in roles:
            if r not in ent["roles"]:
                ent["roles"].append(r)
        if alias_of and alias_of not in ent["aliases"] and normalize_name(alias_of) != norm:
            ent["aliases"].append(normalize_ws(alias_of)[:300])
        ent["_pages"].add(page_no)
        ent["_count"] += 1
        ent["confidence"] = round(max(ent["confidence"], conf), 2)
        mentions.append({"normalized_name": norm, "page_number": page_no, "quote_text": quote[:500]})

    for page_no, text in pages:
        for m in _ROLELINE_RE.finditer(text):
            role = ROLE_WORDS.get(m.group(1).lower(), "other")
            add(clean_person_name(m.group(2)), "individual", [role], page_no, m.group(0).strip(), 0.78)
        for m in _COMPANY_RE.finditer(text):
            add(f"{m.group(1).strip()} {m.group(2).strip()}", "company", [], page_no, m.group(0).strip(), 0.8)
        for m in _RELATION_RE.finditer(text):
            add(m.group(1), "individual", [], page_no, m.group(0).strip(), 0.72, alias_of=m.group(3))
            add(m.group(3), "individual", [], page_no, m.group(0).strip(), 0.6)
        for m in _PERSON_RE.finditer(text):
            add(clean_person_name(m.group(1)), "individual", [], page_no, m.group(0).strip(), 0.62)
        for m in _ADVOCATE_RE.finditer(text):
            add(clean_person_name(m.group(1)), "advocate", ["advocate"], page_no, m.group(0).strip(), 0.7)
        for m in _JUDGE_RE.finditer(text):
            add(m.group(1), "judge", ["judge"], page_no, m.group(0).strip(), 0.8)
        for m in _WITNESS_RE.finditer(text):
            add(m.group(1), "witness", ["witness"], page_no, m.group(0).strip(), 0.85)
        for m in _COURT_RE.finditer(text):
            name = m.group(1)
            cat = "tribunal" if "tribunal" in name.lower() else "court"
            add(name, cat, [], page_no, m.group(0).strip(), 0.8)

    entities = []
    for norm, e in by_norm.items():
        entities.append({"name_as_written": e["name_as_written"], "normalized_name": norm,
                         "category": e["category"], "roles": e["roles"][:5], "aliases": e["aliases"][:5],
                         "confidence": e["confidence"]})
    return entities, mentions[:MAX_ITEMS_PER_KIND * 5]


def _epistemic(sentence: str, doc_type: str) -> tuple[str, str, float, str]:
    """Returns (epistemic, category, confidence, attributed_to). Never promotes to established fact."""
    s = sentence.lower()
    if doc_type in ("order", "judgment") and any(k in s for k in OPERATIVE_CUES):
        return "DOCUMENTARY_STATEMENT", "procedural", 0.72, ""
    if any(k in s for k in ADMIT_CUES):
        m = re.search(r"(?i)(plaintiff|defendant|respondent|petitioner|accused|complainant|appellant)\s+(?:have\s+|has\s+)?(?:admit\w*|acknowledge\w*|concede\w*|do not dispute)", sentence)
        return "ADMISSION", "admission", 0.75, (m.group(1).lower() if m else "")
    if any(k in s for k in DENY_CUES):
        m = re.search(r"(?i)(plaintiff|defendant|respondent|petitioner|accused|complainant|appellant)\s+(?:have\s+|has\s+)?(?:den\w*|dispute\w*|refute\w*|traverse\w*)", sentence)
        return "DENIAL", "denial", 0.75, (m.group(1).lower() if m else "")
    if any(k in s for k in ALLEGATION_CUES):
        return "ALLEGATION", _fact_category(s), 0.66, ""
    return "UNKNOWN", _fact_category(s), 0.5, ""


def _fact_category(s: str) -> str:
    for cat, cues in FACT_CATEGORY_CUES.items():
        if any(k in s for k in cues):
            return cat
    return "other"


def extract_facts(pages: list[tuple[int, str]], doc_type: str) -> list[dict]:
    facts = []
    for page_no, text in pages:
        cursor = 0
        for sent in split_sentences(text)[:MAX_FACTS_PER_PAGE]:
            if len(sent) < 25:
                continue
            epistemic, category, conf, attributed = _epistemic(sent, doc_type)
            start, _ = _find_spans(text, sent, cursor)
            if start is not None:
                cursor = start + 1
            facts.append({"page_number": page_no, "statement_text": sent,
                          "normalized_text": normalize_ws(sent).lower(), "fact_category": category,
                          "epistemic": epistemic, "attributed_to": attributed, "entities": [],
                          "confidence": conf, "char_start": start})
            if len(facts) >= MAX_ITEMS_PER_KIND:
                return facts
    return facts


_PRAYER_RE = re.compile(r"(?is)\bPRAYER\b(.*?)(?=\n\s*(?:SCHEDULE|ANNEXURE|EXHIBIT|VERIFICATION|AFFIDAVIT|PLACE|DATE)\b|\Z)")
_BULLET_RE = re.compile(r"\(\s*([a-z0-9]+)\s*\)")
_COUNTER_RE = re.compile(r"(?i)\bcounter[\s-]?claim\b|\bset[\s-]?off\b|\bcounter\s+suit\b")
_CLAIMANT_RE = re.compile(r"(?i)(plaintiff|petitioner|appellant|complainant)\s+(?:No\.\s*\d+\s+)?([A-Z][^\n,;]{2,60})")
_RELIEF_CUES = ("decree", "damages", "compensation", "injunction", "declaration", "possession", "recovery",
                "maintenance", "divorce", "bail", "quash", "acquit", "convict", "sentence")


def extract_claims(pages: list[tuple[int, str]], doc_type: str, claimant_hint: str = "", opposing_hint: str = "") -> list[dict]:
    """Only explicit relief/counter-claim language becomes a claim. A denial is never a counterclaim."""
    claims = []
    full = "\n".join(t for _, t in pages)
    prayer = _PRAYER_RE.search(full)
    prayer_text = normalize_ws(prayer.group(1))[:2000] if prayer else ""
    prayer_page = 1
    if prayer:
        upto = full.find(prayer.group(1)[:60])
        prayer_page = sum(1 for _, t in pages if full.find(t) <= upto) or 1
    if prayer_text and any(k in prayer_text.lower() for k in _RELIEF_CUES + PRAYER_WORDS):
        bullets = _BULLET_RE.split(prayer_text)
        items = [b.strip() for b in bullets if len(b.strip()) > 12][:8] or [prayer_text]
        for i, item in enumerate(items):
            claims.append({"page_number": prayer_page, "title": f"Relief sought ({i + 1})" if len(items) > 1 else "Relief sought",
                           "description": item[:1000], "claimant": claimant_hint, "opposing_party": opposing_hint,
                           "claim_kind": "main", "relief_requested": item[:1000],
                           "supporting_quotes": [item[:500]], "confidence": 0.7})
    if _COUNTER_RE.search(full):
        for page_no, text in pages:
            for sent in split_sentences(text):
                if _COUNTER_RE.search(sent):
                    claims.append({"page_number": page_no, "title": "Counterclaim",
                                   "description": sent[:1000], "claimant": opposing_hint, "opposing_party": claimant_hint,
                                   "claim_kind": "counterclaim", "relief_requested": sent[:1000],
                                   "supporting_quotes": [sent[:500]], "confidence": 0.68})
                    break
            if any(c["claim_kind"] == "counterclaim" for c in claims):
                break
    return claims[:20]


_DATE_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/]+(January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*(\d{4})\b", re.IGNORECASE)
_DATE_NUM = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")
_DATE_MONTH_YEAR = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*(\d{4})\b", re.IGNORECASE)
_DATE_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
_DATE_RANGE = re.compile(r"(?i)\b(?:between|from)\s+(.{1,60}?)\s+(?:and|to)\s+(.{1,60})")
_RELATIVE_RE = re.compile(r"(?i)\b(\d+\s+(?:day|week|month|year)s?\s+(?:later|earlier|ago)|the\s+(?:same|next|previous)\s+(?:day|week|month|year)|three days later|a week later)\b")
_EVENT_CUE_RE = re.compile(r"(?i)\b(filed|instituted|presented|hearing|listed|adjourned|paid|receiv\w*|deposited|sent|served|issued|wrote|executed|signed|registered|incident|occurred|assault|accident|theft|order|summon|warrant|bail|charge|arrest|cognizance|married|died|born|appointed|terminated|deliver\w*|fail\w*|refus\w*|began|dispatch)\b")


def _normalize_dmy(d: int, m: int, y: int) -> str | None:
    try:
        return datetime(y if y >= 100 else 2000 + y, m, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def extract_events(pages: list[tuple[int, str]]) -> list[dict]:
    events = []
    for page_no, text in pages:
        for sent in split_sentences(text):
            if len(sent) < 25 or not _EVENT_CUE_RE.search(sent):
                continue
            found: dict | None = None
            m = _DATE_DMY.search(sent)
            if m:
                day, mon, yr = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
                norm = _normalize_dmy(day, mon, yr)
                found = {"date_as_written": m.group(0), "normalized_date": norm,
                         "date_precision": "exact" if norm else "unknown"}
            if not found:
                m = _DATE_NUM.search(sent)
                if m:
                    a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    norm = _normalize_dmy(a, b, y) or _normalize_dmy(b, a, y)  # dd/mm or mm/dd
                    found = {"date_as_written": m.group(0), "normalized_date": norm,
                             "date_precision": "exact" if norm else "unknown"}
            if not found:
                m = _DATE_MONTH_YEAR.search(sent)
                if m:
                    found = {"date_as_written": m.group(0),
                             "normalized_date": f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}", "date_precision": "month"}
            if not found:
                m = _DATE_RANGE.search(sent)
                if m:
                    found = {"date_as_written": m.group(0), "normalized_date": None, "date_precision": "range"}
            if not found:
                m = _RELATIVE_RE.search(sent)
                if m:
                    # Never invent an exact date: keep the original expression, no normalization.
                    found = {"date_as_written": m.group(0), "normalized_date": None, "date_precision": "relative"}
            if not found:
                m = _DATE_YEAR.search(sent)
                if m:
                    found = {"date_as_written": m.group(0), "normalized_date": m.group(1), "date_precision": "year"}
            if not found:
                continue
            cat = "other"
            for c, cues in EVENT_CATEGORY_CUES.items():
                if any(k in sent.lower() for k in cues):
                    cat = c
                    break
            events.append({"page_number": page_no, "description": sent[:1000], "event_category": cat,
                           "entities": [], "confidence": 0.72 if found["date_precision"] == "exact" else 0.55, **found})
            if len(events) >= MAX_ITEMS_PER_KIND:
                return events
    return events


_SECTION_RE = re.compile(r"\b[Ss]ection\s+(\d+[A-Z]?(?:\s*\([^)]{1,40}\))?(?:\s*\(\s*[a-z]+\s*\))?)")
_SUBSEC_RE = re.compile(r"\bsub[\s-]?section\s*\(?(\d+[a-z]?)\)?", re.IGNORECASE)
_ARTICLE_RE = re.compile(r"\b[Aa]rticle\s+(\d+[A-Z]?)")
_RULE_RE = re.compile(r"\b((?:Order\s+[IVXLCDM\d]+,?\s*)?Rule\s+\d+[A-Z]?(?:\s*\([^)]{1,30}\))?)")
_CASE_REF_RE = re.compile(r"\b([A-Z][\w.'&\- ]{2,60}?)\s+v\.?\s+([A-Z][\w.'&\- ]{2,60}?)(?=[,;(\s]|$)")
_CITATION_RE = re.compile(r"\b(AIR\s+\d{4}\s+[A-Z]+\s+\d+|\(?(?:19|20)\d{2}\)?\s+\d+\s+SCC\s*(?:\d+)?)\b")


def extract_provisions(pages: list[tuple[int, str]]) -> list[dict]:
    """Captures references exactly as written. Never maps old law to new law (no IPC->BNS rewrite)."""
    refs = []
    for page_no, text in pages:
        for sent in split_sentences(text):
            if len(sent) < 15:
                continue
            window = sent
            acts = [a for a in ACT_NAMES if re.search(rf"\b{re.escape(a)}\b", window, re.IGNORECASE)]
            for m in _SECTION_RE.finditer(sent):
                sub = _SUBSEC_RE.search(sent)
                refs.append({"page_number": page_no, "act_name": acts[0] if acts else "",
                             "provision": f"Section {normalize_ws(m.group(1))}",
                             "subsection": f"sub-section ({sub.group(1)})" if sub else "",
                             "article_rule": "", "court_name": "", "case_name": "", "citation_string": "",
                             "exact_text": sent[:600], "confidence": 0.82 if acts else 0.6})
            for m in _ARTICLE_RE.finditer(sent):
                if "constitution" in sent.lower() or not acts:
                    refs.append({"page_number": page_no, "act_name": acts[0] if acts else "", "provision": "",
                                 "subsection": "", "article_rule": f"Article {m.group(1)}", "court_name": "",
                                 "case_name": "", "citation_string": "", "exact_text": sent[:600], "confidence": 0.78})
            for m in _RULE_RE.finditer(sent):
                refs.append({"page_number": page_no, "act_name": acts[0] if acts else "", "provision": "",
                             "subsection": "", "article_rule": normalize_ws(m.group(1)), "court_name": "",
                             "case_name": "", "citation_string": "", "exact_text": sent[:600], "confidence": 0.72})
            for m in _CASE_REF_RE.finditer(sent):
                refs.append({"page_number": page_no, "act_name": "", "provision": "", "subsection": "",
                             "article_rule": "", "court_name": "", "case_name": normalize_ws(m.group(0))[:200],
                             "citation_string": "", "exact_text": sent[:600], "confidence": 0.62})
            for m in _CITATION_RE.finditer(sent):
                refs.append({"page_number": page_no, "act_name": "", "provision": "", "subsection": "",
                             "article_rule": "", "court_name": "", "case_name": "", "citation_string": m.group(0),
                             "exact_text": sent[:600], "confidence": 0.8})
            if len(refs) >= MAX_ITEMS_PER_KIND:
                return refs
    return refs


_EXHIBIT_RE = re.compile(r"(?i)\b(exhibit|annexure|ex\.|ann\.)\s*[-–:]?\s*([A-Z]?-?\d+[A-Z]?(?:\s*\/\s*\d+)?)")
_PRESENCE_CUES = {"attached": ("attached", "enclosed", "annexed", "appended", "enclosure"),
                  "contained": ("contains", "reproduced below", "set out below", "quoted"),
                  "mentioned": ("referred", "relied", "mentioned", "marked")}


def extract_evidence(pages: list[tuple[int, str]]) -> list[dict]:
    refs = []
    for page_no, text in pages:
        for sent in split_sentences(text):
            if len(sent) < 15:
                continue
            s = sent.lower()
            etype = "other"
            for t, cues in EVIDENCE_TYPE_CUES.items():
                if any(k in s for k in cues):
                    etype = t
                    break
            exhibits = list(_EXHIBIT_RE.finditer(sent))
            if not exhibits and etype == "other":
                continue
            presence = "unclear"
            for p, cues in _PRESENCE_CUES.items():
                if any(k in s for k in cues):
                    presence = p
                    break
            # One reference per exhibit marker so co-cited annexures are never silently dropped.
            for exhibit in exhibits or [None]:
                refs.append({"page_number": page_no, "description": sent[:600], "evidence_type": etype,
                             "exhibit_ref": normalize_ws(exhibit.group(0))[:100] if exhibit else "",
                             "related_party": "", "evidence_presence": presence,
                             "confidence": 0.7 if exhibit else 0.55})
                if len(refs) >= MAX_ITEMS_PER_KIND:
                    return refs
    return refs


_RUPEE_RE = re.compile(r"₹\s*([\d,]+(?:\.\d{1,2})?)")
_RS_UNIT_RE = re.compile(r"\bRs\.?\s*(\d+(?:\.\d+)?)\s*(lakh|lac|crore|thousand|hundred)\b", re.IGNORECASE)
_RS_RE = re.compile(r"\bRs\.?\s*([\d,]+(?:\.\d{1,2})?)")
_INR_RE = re.compile(r"\bINR\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_UNIT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(lakh|lac|crore|thousand|hundred)\b", re.IGNORECASE)
_WORD_AMOUNT_RE = re.compile(r"(?i)\bRupees\s+([A-Za-z\s\-and]+?)\s*(Lakh|Lac|Crore|Thousand|Hundred|Only)\b")
_PAID_CUES = ("paid", "received", "deposited", "credited", "discharged", "settled in full")
_DUE_CUES = ("due", "payable", "outstanding", "demanded", "arrears", "unpaid")


def _parse_indian_grouped(num: str) -> float | None:
    try:
        return float(num.replace(",", ""))
    except ValueError:
        return None


def _parse_number_words(words: str) -> float | None:
    total, current = 0.0, 0.0
    for w in re.split(r"[\s\-]+", words.lower()):
        if w in ("and", ""):
            continue
        if w in NUMBER_WORDS:
            current += NUMBER_WORDS[w]
        elif w in MAGNITUDES:
            current = (current or 1) * MAGNITUDES[w]
            if MAGNITUDES[w] >= 1000:
                total += current
                current = 0.0
        else:
            return None
    return total + current or None


def _indian_value(text: str) -> tuple[str, float | None]:
    m = _RS_UNIT_RE.search(text)
    if m:
        try:
            mult = {"lakh": 1e5, "lac": 1e5, "crore": 1e7, "thousand": 1e3, "hundred": 1e2}[m.group(2).lower()]
            return m.group(0), float(m.group(1)) * mult
        except ValueError:
            return m.group(0), None
    m = _RUPEE_RE.search(text) or _RS_RE.search(text) or _INR_RE.search(text)
    if m:
        return m.group(0), _parse_indian_grouped(m.group(1))
    m = _UNIT_RE.search(text)
    if m:
        unit = m.group(2).lower()
        mult = {"lakh": 1e5, "lac": 1e5, "crore": 1e7, "thousand": 1e3, "hundred": 1e2}[unit]
        try:
            return m.group(0), float(m.group(1)) * mult
        except ValueError:
            return m.group(0), None
    m = _WORD_AMOUNT_RE.search(text)
    if m:
        words, tail = m.group(1), m.group(2).lower()
        base = _parse_number_words(words)
        if base is None:
            return m.group(0), None
        mult = {"lakh": 1e5, "lac": 1e5, "crore": 1e7, "thousand": 1e3, "hundred": 1e2}.get(tail, 1)
        return m.group(0), base * mult
    return "", None


def extract_financials(pages: list[tuple[int, str]]) -> list[dict]:
    recs = []
    for page_no, text in pages:
        for sent in split_sentences(text):
            if len(sent) < 10 or not re.search(r"₹|\bRs\.?\b|\bINR\b|\bRupees\b|\b(lakh|lac|crore)\b", sent, re.IGNORECASE):
                continue
            amount_text, value = _indian_value(sent)
            if not amount_text:
                continue
            s = sent.lower()
            status = "paid" if any(k in s for k in _PAID_CUES) else ("due" if any(k in s for k in _DUE_CUES) else "unknown")
            cat = "other"
            for c, cues in FIN_CATEGORY_CUES.items():
                if any(k in s for k in cues):
                    cat = c
                    break
            payer, payee = "", ""
            m = re.search(r"(?i)paid\s+by\s+([A-Z][^\n,;]{2,60})\s+to\s+([A-Z][^\n,;]{2,60})", sent)
            if m:
                payer, payee = normalize_ws(m.group(1))[:300], normalize_ws(m.group(2))[:300]
            else:
                m = re.search(r"(?i)received\s+(?:by\s+([A-Z][^\n,;]{2,60})\s+)?from\s+([A-Z][^\n,;]{2,60})", sent)
                if m:
                    payee, payer = (normalize_ws(m.group(1))[:300] if m.group(1) else ""), normalize_ws(m.group(2))[:300]
            recs.append({"page_number": page_no, "sentence": sent[:1000], "amount_text": amount_text[:300],
                         "currency": "INR", "amount_value": value, "fin_category": cat, "payer": payer, "payee": payee,
                         "date_text": "", "payment_status": status,
                         "confidence": 0.85 if value is not None else 0.5})
            if len(recs) >= MAX_ITEMS_PER_KIND:
                return recs
    return recs


def _tokens(text: str) -> set[str]:
    stop = {"that", "this", "with", "from", "have", "been", "were", "said", "will", "shall", "upon", "which", "their"}
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in stop}


def _overlap(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta), len(tb))


def find_contradictions(case_items: list[dict]) -> list[dict]:
    """Candidate detector only. Returns review flags with reasons — never verdicts.

    case_items: persisted fact/financial/event rows as dicts with document ids + page numbers.
    """
    cands = []
    facts = [i for i in case_items if i["kind"] == "fact"]
    fins = [i for i in case_items if i["kind"] == "financial"]
    events = [i for i in case_items if i["kind"] == "event"]
    for i, f1 in enumerate(facts):
        for f2 in facts[i + 1:]:
            if f1["document_id"] == f2["document_id"] and f1["page_number"] == f2["page_number"]:
                continue
            pair = {f1["epistemic"], f2["epistemic"]}
            if pair == {"ALLEGATION", "DENIAL"} and _overlap(f1["statement_text"], f2["statement_text"]) >= 0.4:
                cands.append({"statement_a": f1["statement_text"][:800], "document_a_id": f1["document_id"],
                              "page_a": f1["page_number"], "statement_b": f2["statement_text"][:800],
                              "document_b_id": f2["document_id"], "page_b": f2["page_number"],
                              "reason": "An allegation in one document and a denial in another overlap on the same "
                                        "subject matter. Potential inconsistency — review required.",
                              "confidence": 0.6})
    for i, a in enumerate(fins):
        for b in fins[i + 1:]:
            if a["document_id"] == b["document_id"] or a["amount_value"] is None or b["amount_value"] is None:
                continue
            if a["amount_value"] != b["amount_value"] and _overlap(a.get("context", ""), b.get("context", "")) >= 0.35:
                cands.append({"statement_a": a["amount_text"], "document_a_id": a["document_id"],
                              "page_a": a["page_number"], "statement_b": b["amount_text"],
                              "document_b_id": b["document_id"], "page_b": b["page_number"],
                              "reason": "Different monetary amounts appear in similar contexts across documents. "
                                        "Potential inconsistency — review required.", "confidence": 0.55})
    for i, e1 in enumerate(events):
        for e2 in events[i + 1:]:
            if e1["document_id"] == e2["document_id"] or not e1["normalized_date"] or not e2["normalized_date"]:
                continue
            if e1["normalized_date"] != e2["normalized_date"] and _overlap(e1["description"], e2["description"]) >= 0.4:
                cands.append({"statement_a": e1["description"][:800], "document_a_id": e1["document_id"],
                              "page_a": e1["page_number"], "statement_b": e2["description"][:800],
                              "document_b_id": e2["document_id"], "page_b": e2["page_number"],
                              "reason": "Similar events carry different dates across documents. "
                                        "Potential inconsistency — review required.", "confidence": 0.55})
    return cands[:20]
