"""Authority resolution against the Phase 7 legal corpus.

Never invents an authority: candidates come only from ingested rows. When
several rows plausibly match, all are returned with distinguishing metadata
and the caller — never this module — decides. No automatic substitution.
"""
from app.citation import parse as C


def _judgment_card(j) -> dict:
    return {"id": j.id, "kind": "judgment", "case_title": j.case_title,
            "court": j.court, "court_level": j.court_level,
            "bench": j.bench, "case_number": j.case_number,
            "judgment_date": j.judgment_date,
            "neutral_citation": j.neutral_citation or "",
            "reported_citation": j.reported_citation or "",
            "is_fixture": bool(j.is_fixture),
            "source_type": j.source_type,
            "verification_status": j.verification_status,
            "source_url": j.source_url or ""}


def _statute_card(s, provision=None) -> dict:
    card = {"id": s.id, "kind": "statute", "title": s.title,
            "short_title": s.short_title, "act_number": s.act_number,
            "year": s.year, "status": s.status,
            "is_fixture": bool(s.is_fixture),
            "official_source_url": s.official_source_url or ""}
    if provision is not None:
        card["provision_id"] = provision.id
        card["section"] = provision.section_number
        card["heading"] = provision.heading
        card["effective_from"] = provision.effective_from
        card["effective_to"] = provision.effective_to
    return card


def _score_judgment(j, parsed: dict) -> tuple[float, list[str]]:
    score, reasons = 0.0, []
    want_cit = (parsed.get("citation") or parsed.get("neutral_citation")
                or parsed.get("reported_citation") or "").strip().lower()
    if want_cit:
        hay = " ".join([j.neutral_citation or "", j.reported_citation or ""]).lower()
        if want_cit and want_cit in hay:
            score += 3.0
            reasons.append("citation match")
    want_no = (parsed.get("case_number") or "").strip().lower()
    if want_no and want_no == (j.case_number or "").lower():
        score += 2.5
        reasons.append("case-number match")
    want_title = (parsed.get("case_title") or "").strip().lower()
    if want_title:
        jt = (j.case_title or "").lower()
        if want_title == jt:
            score += 2.0
            reasons.append("exact title match")
        elif want_title in jt or jt in want_title:
            score += 1.0
            reasons.append("partial title match")
    want_court = (parsed.get("court") or "").strip().lower()
    if want_court and want_court in (j.court or "").lower():
        score += 1.0
        reasons.append("court match")
    want_year = (parsed.get("year") or "").strip()
    if want_year and j.judgment_date and want_year in j.judgment_date:
        score += 0.5
        reasons.append("year match")
    return score, reasons


def resolve_judgment(db, parsed: dict, limit: int = 5) -> dict:
    """Returns {status, candidates, selected}. status is one of
    resolved|ambiguous|not_found — never a fabricated authority."""
    from app.db.models import Judgment
    from app.research.retrieval import search_judgments
    query_bits = [parsed.get("citation") or "", parsed.get("case_title") or "",
                  parsed.get("case_number") or ""]
    query = " ".join(b for b in query_bits if b).strip()
    cands: dict[str, dict] = {}
    if query:
        for h in search_judgments(db, query, {}, limit=20):
            if h.kind != "judgment":
                continue
            j = db.get(Judgment, h.meta.get("id"))
            if j is None:
                continue
            s, reasons = _score_judgment(j, parsed)
            if s > 0:
                cands[j.id] = {"card": _judgment_card(j), "score": s,
                               "matched_on": (h.matched_on or []) + reasons}
    # exact-citation sweep over the whole table (retrieval may miss punctuation)
    want_cit = (parsed.get("citation") or parsed.get("neutral_citation")
                or parsed.get("reported_citation") or "").strip().lower()
    if want_cit:
        for j in db.query(Judgment).all():
            hay = " ".join([j.neutral_citation or "", j.reported_citation or ""]).lower()
            if want_cit in hay and j.id not in cands:
                s, reasons = _score_judgment(j, parsed)
                cands[j.id] = {"card": _judgment_card(j), "score": max(s, 3.0),
                               "matched_on": ["exact citation sweep"] + reasons}
    ranked = sorted(cands.values(), key=lambda c: c["score"], reverse=True)[:limit]
    if not ranked:
        return {"status": "not_found", "candidates": [], "selected": None}
    if len(ranked) > 1 and ranked[0]["score"] - ranked[1]["score"] < 0.5:
        return {"status": "ambiguous", "candidates": ranked, "selected": None}
    return {"status": "resolved", "candidates": ranked, "selected": ranked[0]}


def resolve_statute(db, parsed: dict, limit: int = 5) -> dict:
    from app.db.models import Statute, StatutoryProvision
    cands: list[dict] = []
    want_title = (parsed.get("statute_title") or "").strip()
    want_no = (parsed.get("act_number") or "").strip()
    want_sec = (parsed.get("section") or "").strip()
    q = db.query(Statute)
    if want_title:
        like = f"%{want_title}%"
        q = q.filter((Statute.title.ilike(like)) | (Statute.short_title.ilike(like)))
    if want_no:
        q = q.filter(Statute.act_number.ilike(f"%{want_no}%"))
    for s in q.limit(20).all():
        score, reasons = 0.0, []
        if want_title:
            wl = want_title.lower()
            if wl == (s.title or "").lower() or wl == (s.short_title or "").lower():
                score += 2.0
                reasons.append("exact statute-title match")
            else:
                score += 1.0
                reasons.append("partial statute-title match")
        if want_no and want_no.lower() in (s.act_number or "").lower():
            score += 1.5
            reasons.append("act-number match")
        prov = None
        if want_sec:
            prov = db.query(StatutoryProvision).filter_by(
                statute_id=s.id, section_number=want_sec).first()
            if prov is None:
                prov = db.query(StatutoryProvision).filter(
                    StatutoryProvision.statute_id == s.id,
                    StatutoryProvision.section_number.ilike(f"%{want_sec}%")).first()
            if prov is not None:
                score += 2.0
                reasons.append("section match")
            else:
                score -= 1.0
                reasons.append("section not found in this statute")
        cands.append({"card": _statute_card(s, prov), "score": score,
                      "matched_on": reasons,
                      "section_found": prov is not None})
    cands.sort(key=lambda c: c["score"], reverse=True)
    cands = [c for c in cands if c["score"] > 0][:limit]
    if not cands:
        return {"status": "not_found", "candidates": [], "selected": None}
    if len(cands) > 1 and cands[0]["score"] - cands[1]["score"] < 0.5:
        return {"status": "ambiguous", "candidates": cands, "selected": None}
    return {"status": "resolved", "candidates": cands, "selected": cands[0]}


def resolve(db, parsed: dict, authority_kind: str = "judgment") -> dict:
    kind = C.kind_of(parsed, authority_kind)
    if kind == "statute":
        return {**resolve_statute(db, parsed), "kind": "statute"}
    return {**resolve_judgment(db, parsed), "kind": "judgment"}


def freeze_authority(db, kind: str, authority_id: str) -> dict:
    """Frozen JSON snapshot of the resolved authority + paragraphs/provision,
    so later corpus changes cannot rewrite verification history."""
    if kind == "judgment":
        from app.db.models import Judgment, JudgmentParagraph, LegalSource
        j = db.get(Judgment, authority_id)
        if not j:
            return {}
        src = db.get(LegalSource, j.source_id) if j.source_id else None
        paras = db.query(JudgmentParagraph).filter_by(judgment_id=j.id).all()
        return {"authority": _judgment_card(j),
                "checksum": j.checksum,
                "source": {"name": src.name if src else "",
                           "category": src.category if src else "",
                           "official": bool(src.official) if src else False,
                           "licensing": (src.licensing or {}) if src else {}} if src else {},
                "paragraphs": [{"id": p.id, "para_number": p.para_number,
                                "para_text": p.para_text,
                                "source_page": p.source_page,
                                "extraction_method": p.extraction_method}
                               for p in paras]}
    from app.db.models import Statute, StatutoryProvision
    s = db.get(Statute, authority_id)
    if not s:
        return {}
    provs = db.query(StatutoryProvision).filter_by(statute_id=s.id).all()
    return {"authority": _statute_card(s),
            "checksum": s.checksum,
            "source": {},
            "provisions": [{"id": p.id, "section_number": p.section_number,
                            "heading": p.heading, "provision_text": p.provision_text,
                            "effective_from": p.effective_from,
                            "effective_to": p.effective_to,
                            "official_source_ref": p.official_source_ref}
                           for p in provs]}
