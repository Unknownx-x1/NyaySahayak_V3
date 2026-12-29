"""Quotation comparison engine.

Compares a user-supplied quotation against retrieved original text. Exact means
exact: normalization is limited to whitespace, quote/dash glyphs, and — only
as a separate, labelled tier — punctuation and case. Words that change legal
meaning (modals, negations, conditions, exceptions, quantities, defined terms,
qualifiers) are ALWAYS material, no matter how high the surface similarity.
"""
import difflib
import re
import unicodedata

NEGATIONS = {"not", "no", "never", "neither", "nor", "none", "cannot", "can't",
             "won't", "don't", "doesn't", "didn't", "isn't", "aren't", "wasn't",
             "weren't", "hasn't", "haven't", "hadn't", "without", "unless"}
MODALS = {"shall", "may", "must", "might", "can", "could", "should", "would",
          "ought", "need"}
CONDITIONALS = {"if", "when", "where", "whereas", "provided", "subject", "notwithstanding",
                "except", "unless", "only", "solely", "save", "notwithstanding"}
MATERIAL_WORDS = NEGATIONS | MODALS | CONDITIONALS
ELLIPSIS = re.compile(r"(\[\s*\.\.\.\s*\]|\u2026|\.\.\.)")


def _squash_ws(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("\u00a0", " ")).strip()


def _glyph_fold(t: str) -> str:
    t = unicodedata.normalize("NFKC", t or "")
    return (t.replace("\u2018", "'").replace("\u2019", "'")
             .replace("\u201c", '"').replace("\u201d", '"')
             .replace("\u2013", "-").replace("\u2014", "-"))


def _bare(t: str) -> str:
    """Aggressive tier: lowercased, no punctuation. Used ONLY for the labelled
    normalized tier — never to upgrade a material difference to exact."""
    return re.sub(r"[^a-z0-9\s]", "", _squash_ws(_glyph_fold(t)).lower())


def _words(t: str) -> list[str]:
    return _squash_ws(_glyph_fold(t)).split(" ")


def word_diff(supplied: str, retrieved: str, limit: int = 60) -> list[dict]:
    sm = difflib.SequenceMatcher(a=_words(supplied), b=_words(retrieved),
                                 autojunk=False)
    out: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        out.append({"op": tag,
                    "supplied": " ".join(_words(supplied)[i1:i2]),
                    "retrieved": " ".join(_words(retrieved)[j1:j2])})
        if len(out) >= limit:
            break
    return out


def material_changes(diffs: list[dict]) -> list[dict]:
    """Any diff touching a meaning-bearing word is material."""
    flagged: list[dict] = []
    for d in diffs:
        touched = set(re.findall(r"[A-Za-z']+", (d["supplied"] + " " + d["retrieved"]).lower()))
        hit = sorted(touched & MATERIAL_WORDS)
        nums = set(re.findall(r"\d+", d["supplied"])) ^ set(re.findall(r"\d+", d["retrieved"]))
        if hit or nums:
            flagged.append({**d, "material_words": hit,
                            "number_change": sorted(nums)})
    return flagged


def _ellipsis_fragments(supplied: str) -> list[str] | None:
    if not ELLIPSIS.search(supplied):
        return None
    parts = [p.strip(" .") for p in ELLIPSIS.split(supplied) if p and not ELLIPSIS.fullmatch(p)]
    return [p for p in parts if p]


def compare(supplied: str, retrieved: str) -> dict:
    """Returns {outcome, tier, coverage, diffs, material_changes, ...}.

    Outcomes: EXACT_MATCH | PARTIAL_MATCH | MISMATCH | NOT_FOUND |
    UNABLE_TO_VERIFY | NOT_APPLICABLE.
    """
    sup = supplied or ""
    ret = retrieved or ""
    if not sup.strip():
        return {"outcome": "NOT_APPLICABLE", "tier": "none",
                "explanation": "No quotation was supplied, so there is nothing to compare.",
                "coverage": 0.0, "diffs": [], "material_changes": []}
    if not ret.strip():
        return {"outcome": "UNABLE_TO_VERIFY", "tier": "none",
                "explanation": "No retrievable original text is available for comparison.",
                "coverage": 0.0, "diffs": [], "material_changes": []}
    if sup == ret:
        return {"outcome": "EXACT_MATCH", "tier": "verbatim",
                "explanation": "Character-for-character identical.",
                "coverage": 1.0, "diffs": [], "material_changes": []}
    if _squash_ws(_glyph_fold(sup)) == _squash_ws(_glyph_fold(ret)):
        return {"outcome": "EXACT_MATCH", "tier": "whitespace-normalized",
                "explanation": "Identical after whitespace/glyph normalization.",
                "coverage": 1.0, "diffs": [], "material_changes": []}
    # ellipsis-aware containment BEFORE any punitive diffing
    frags = _ellipsis_fragments(sup)
    if frags:
        hay = _squash_ws(_glyph_fold(ret))
        missing = [f for f in frags if _squash_ws(_glyph_fold(f)) not in hay]
        if not missing:
            return {"outcome": "PARTIAL_MATCH", "tier": "ellipsis",
                    "explanation": ("All quoted fragments appear in order in the original; "
                                    "omitted passages are marked with an ellipsis."),
                    "coverage": round(sum(len(f) for f in frags) / max(len(hay), 1), 4),
                    "diffs": [], "material_changes": []}
    ns, nr = _squash_ws(_glyph_fold(sup)), _squash_ws(_glyph_fold(ret))
    if ns in nr or nr in ns:
        longer = max(len(ns), len(nr))
        return {"outcome": "PARTIAL_MATCH", "tier": "containment",
                "explanation": ("One side is a contiguous substring of the other: "
                                "partial quotation, not a full match."),
                "coverage": round(len(ns) / longer, 4) if longer else 0.0,
                "diffs": word_diff(sup, ret), "material_changes": []}
    if _bare(sup) == _bare(ret):
        return {"outcome": "EXACT_MATCH", "tier": "punctuation/case-normalized",
                "explanation": ("Identical after punctuation/case normalization only. "
                                "No word differs."),
                "coverage": 1.0, "diffs": [], "material_changes": []}
    diffs = word_diff(sup, ret)
    mats = material_changes(diffs)
    if mats:
        return {"outcome": "MISMATCH", "tier": "material-word-change",
                "explanation": ("Materially altered wording: a changed modal, negation, "
                                "condition, exception or number. Never an exact match."),
                "coverage": _coverage(sup, ret), "diffs": diffs,
                "material_changes": mats}
    cov = _coverage(sup, ret)
    if cov >= 0.85:
        return {"outcome": "PARTIAL_MATCH", "tier": "near-match",
                "explanation": ("Close wording with non-material differences; "
                                "still not exact — do not quote as verbatim."),
                "coverage": cov, "diffs": diffs, "material_changes": []}
    return {"outcome": "MISMATCH", "tier": "different-text",
            "explanation": "The supplied quotation does not match the retrieved passage.",
            "coverage": cov, "diffs": diffs, "material_changes": mats}


def _coverage(supplied: str, retrieved: str) -> float:
    sm = difflib.SequenceMatcher(a=_bare(supplied), b=_bare(retrieved), autojunk=False)
    return round(sm.ratio(), 4)


def best_passage(supplied: str, passages: list[dict]) -> dict | None:
    """Pick the retrieved passage the quotation most plausibly comes from.

    Returns the passage plus its comparison. Never invents text: every
    candidate is a retrieved row verbatim."""
    if not (supplied or "").strip() or not passages:
        return None
    scored = []
    for p in passages:
        c = compare(supplied, p.get("para_text", "") or p.get("text", ""))
        scored.append((c["coverage"], p, c))
    scored.sort(key=lambda t: t[0], reverse=True)
    if not scored or scored[0][0] <= 0.0:
        return None
    _, passage, comparison = scored[0]
    return {"passage": passage, "comparison": comparison}
