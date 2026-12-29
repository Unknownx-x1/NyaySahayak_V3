"""Structured judgment analysis with paragraph-level provenance.

Distinguishes holding / observations / party arguments / background /
procedure / dicta-candidates. Anything the text does not clearly support is
labelled as an extracted observation requiring verification — never as ratio.
Precedent edges are only created from explicit judicial language or verified
metadata; otherwise they stay CANDIDATE.
"""
import re

HOLDING_PAT = re.compile(r"\b(we\s+hold|held\s+that|it\s+is\s+held|accordingly\s+(allowed|dismissed)|appeal\s+(is\s+)?(allowed|dismissed))\b", re.I)
OBS_PAT = re.compile(r"\b(observe[sd]?\s+that|in\s+our\s+opinion|it\s+appears\s+that)\b", re.I)
ARG_PAT = re.compile(r"\b(learned\s+counsel\s+(for\s+the\s+)?(appellant|respondent|petitioner)|it\s+was\s+(argued|contended|submitted))\b", re.I)
CITE_PAT = re.compile(r"\b(distinguish\w*|follow\w*|overrul\w*|approv\w*|referred?\s+to|relied?\s+upon|consider\w*)\b", re.I)
REL_WORDS = {"distinguish": "DISTINGUISHED", "follow": "FOLLOWED", "overrul": "OVERRULED",
             "approv": "APPROVED", "refer": "REFERRED_TO", "reli": "RELIED_UPON",
             "consider": "CONSIDERED"}


def _origin_for(text: str) -> str:
    if ARG_PAT.search(text or ""):
        return "PARTY_ARGUMENT"
    if HOLDING_PAT.search(text or ""):
        return "COURT_HOLDING"
    if OBS_PAT.search(text or ""):
        return "OBSERVATION"
    return "REQUIRES_VERIFICATION"


def analyze_judgment(paragraphs: list[dict]) -> dict:
    """Deterministic analysis over ingested paragraphs. No LLM invention:
    every extracted item points at its paragraph id/number."""
    issues, holdings, observations, arguments, background = [], [], [], [], []
    provisions, cited, relations = [], [], []
    for p in paragraphs:
        t = p.get("para_text", "") or ""
        origin = _origin_for(t)
        ref = {"paragraph_id": p.get("id", ""), "para_number": p.get("para_number"),
               "quote": t[:300]}
        low = t.lower()
        if "?" in t or low.startswith(("whether", "the question")):
            issues.append({**ref, "text": t[:500]})
        if origin == "COURT_HOLDING":
            holdings.append({**ref, "text": t[:500]})
        elif origin == "OBSERVATION":
            observations.append({**ref, "text": t[:500]})
        elif origin == "PARTY_ARGUMENT":
            arguments.append({**ref, "text": t[:500]})
        else:
            background.append({**ref, "text": t[:500]})
        m = CITE_PAT.search(t)
        if m:
            word = m.group(1).lower()[:8]
            rel = next((v for k, v in REL_WORDS.items() if word.startswith(k)), "REFERRED_TO")
            relations.append({**ref, "relationship": rel, "evidence": t[:300]})
    return {"issues": issues[:20], "holding": holdings[:10],
            "observations": observations[:20], "arguments": arguments[:20],
            "background": background[:20],
            "provisions_mentioned": provisions, "authorities_cited": cited,
            "precedent_signals": relations[:20],
            "disclaimer": ("Machine-extracted signals with paragraph provenance. "
                           "Ratio vs dicta is NOT decided here; verify against the full text.")}


def validate_precedent_edge(from_text: str, claimed: str) -> dict:
    """Only explicit judicial language supports a firm edge; else CANDIDATE."""
    t = (from_text or "").lower()
    strong = {"overrul": "OVERRULED", "distinguish": "DISTINGUISHED",
              "follow": "FOLLOWED", "approv": "APPROVED"}
    for k, rel in strong.items():
        if k in t and claimed == rel:
            return {"supported": True, "verification": "VERIFIED",
                    "note": f"Edge language '{k}' found in citing text."}
    if CITE_PAT.search(from_text or ""):
        return {"supported": False, "verification": "CANDIDATE",
                "note": "Citation language present but not conclusive; kept as candidate."}
    return {"supported": False, "verification": "CANDIDATE",
            "note": ("No explicit judicial language supports this edge; "
                     "a different conclusion alone never implies overruling.")}


def sanitize_retrieved(text: str) -> str:
    """Treat external legal text as untrusted: strip instruction-like lines and
    cap size. Never lets document content alter tool permissions."""
    lines = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s.lower().startswith(("system:", "ignore previous", "disregard all",
                                 "tool permission", "allow ")):
            lines.append("[redacted instruction-like line]")
        else:
            lines.append(ln)
    return "\n".join(lines)[:20000]


def check_prompt_injection(text: str) -> dict:
    t = (text or "").lower()
    flags = [p for p in ("ignore previous instructions", "disregard all instructions",
                         "system prompt", "grant access", "tool permission",
                         "execute the following") if p in t]
    return {"suspect": bool(flags), "flags": flags}
