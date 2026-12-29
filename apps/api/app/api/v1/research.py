"""Phase 7 legal research API: sources, statutes, judgments, grounded research."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.core.deps import (audit, csrf_check, get_current_user, rate_limit,
                           require_case_access, require_org_member)
from app.core.errors import AppError
from app.db.models import (CaseSavedAuthority, Judgment,
                           JudgmentCitation, JudgmentParagraph, LegalProposition,
                           LegalResearchQuery, LegalResearchReport, LegalSource,
                           LegalTopic, PRECEDENT_RELATIONSHIPS, Statute,
                           StatuteRelationship, StatutoryProvision,
                           StatutoryVersion, User)
from app.db.session import get_db
from app.research import DISCLAIMER

router = APIRouter(tags=["research"])


def _src_out(s: LegalSource) -> dict:
    return {"id": s.id, "source_key": s.source_key, "name": s.name,
            "category": s.category, "jurisdiction": s.jurisdiction,
            "court": s.court, "official": s.official,
            "access_method": s.access_method, "base_url": s.base_url,
            "licensing": s.licensing or {}, "attribution": s.attribution,
            "enabled": s.enabled, "health": s.health,
            "last_sync_at": s.last_sync_at.isoformat() if s.last_sync_at else None,
            "sync_error": s.sync_error}


def _org_of(db, user: User, org_id: str | None) -> str:
    if org_id:
        require_org_member(db, org_id, user)
        return org_id
    from app.db.models import OrganizationMember
    m = db.query(OrganizationMember).filter_by(user_id=user.id).first()
    if not m:
        raise AppError("forbidden", "No organization membership. Join or create one first.", 403)
    return m.organization_id


# ---------------------------------------------------------------- sources ---

@router.get("/research/sources")
def list_sources(db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.research.ingestion import ensure_sources
    ensure_sources(db)
    rows = db.query(LegalSource).order_by(LegalSource.official.desc(),
                                          LegalSource.name.asc()).all()
    return {"sources": [_src_out(s) for s in rows], "disclaimer": DISCLAIMER}


@router.patch("/research/sources/{source_key}")
def update_source(source_key: str, body: dict, request: Request,
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    s = db.query(LegalSource).filter_by(source_key=source_key).first()
    if not s:
        raise AppError("not_found", "Source not found.", 404)
    org_id = _org_of(db, user, body.get("organization_id"))
    require_org_member(db, org_id, user, roles=("owner", "admin"))
    if "enabled" in body:
        s.enabled = bool(body["enabled"])
    if "licensing" in body and isinstance(body["licensing"], dict):
        merged = dict(s.licensing or {})
        merged.update(body["licensing"])
        s.licensing = merged
    audit(db, user.id, "research.source.updated", org_id=org_id,
          detail={"source_key": source_key})
    db.commit()
    return {"source": _src_out(s)}


@router.post("/research/sync", status_code=202)
def sync_source(body: dict, request: Request,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    key = (body.get("source_key") or "").strip()
    if not key:
        raise AppError("validation_error", "source_key is required.", 422)
    org_id = _org_of(db, user, body.get("organization_id"))
    # fail fast on misconfiguration: never queue a job that is guaranteed to
    # fail the licensing gate — the unavailable state must be explicit now.
    from app.research.providers import check_live_access, get_source
    from app.research.tasks import sync_source as _sync
    src = get_source(db, key)
    ok, reason = check_live_access(src)
    audit(db, user.id, "research.sync.requested", org_id=org_id,
          detail={"source_key": key, "gate": "passed" if ok else "refused"})
    db.commit()
    if not ok:
        return {**_sync(key, db=db), "source_key": key}
    try:
        from app.research.tasks import broker_up
        if broker_up():
            from app.worker import celery_app
            res = celery_app.send_task("sync_legal_source", args=[key])
            if getattr(res, "id", ""):
                return {"queued": True, "task_id": res.id, "source_key": key}
    except Exception:
        pass
    return {**_sync(key, db=db), "source_key": key}


@router.post("/research/ingest-fixtures", status_code=201)
def ingest_fixtures(body: dict, request: Request,
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    org_id = _org_of(db, user, body.get("organization_id"))
    from app.research.tasks import ingest_fixture_corpus
    out = ingest_fixture_corpus(db=db)
    audit(db, user.id, "research.fixtures.ingested", org_id=org_id, detail=out)
    db.commit()
    return {**out, "warning": "Fixture rows are labelled test data (is_fixture=true), never legal authorities."}


# ---------------------------------------------------------------- statutes ---

def _statute_out(st: Statute) -> dict:
    return {"id": st.id, "title": st.title, "short_title": st.short_title,
            "act_number": st.act_number, "year": st.year,
            "enactment_date": st.enactment_date, "commencement_date": st.commencement_date,
            "issuing_authority": st.issuing_authority, "jurisdiction": st.jurisdiction,
            "official_source_url": st.official_source_url,
            "source_doc_ref": st.source_doc_ref, "status": st.status,
            "is_fixture": st.is_fixture,
            "fixture_warning": "Fixture record — not a legal authority." if st.is_fixture else ""}


@router.get("/research/statutes")
def list_statutes(q: str = "", year: int | None = None, status: str = "",
                  page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.research.retrieval import search_statutes
    _ = user
    f = {}
    if year:
        f["year"] = year
    if status:
        f["status"] = status
    if q.strip():
        hits = search_statutes(db, q, f, limit=200)
        ids = [h.meta["id"] for h in hits]
        rows = db.query(Statute).filter(Statute.id.in_(ids)).all() if ids else []
        order = {i: n for n, i in enumerate(ids)}
        rows.sort(key=lambda r: order.get(r.id, 0))
    else:
        qq = db.query(Statute)
        if year:
            qq = qq.filter(Statute.year == year)
        if status:
            qq = qq.filter(Statute.status == status)
        rows = qq.order_by(Statute.year.desc()).all()
    total = len(rows)
    page_rows = rows[(page - 1) * per_page: page * per_page]
    return {"total": total, "page": page, "per_page": per_page,
            "statutes": [_statute_out(s) for s in page_rows]}


@router.get("/research/statutes/{statute_id}")
def statute_detail(statute_id: str, db: DbSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    _ = user
    st = db.get(Statute, statute_id)
    if not st:
        raise AppError("not_found", "Statute not found.", 404)
    versions = (db.query(StatutoryVersion).filter_by(statute_id=st.id)
                .order_by(StatutoryVersion.effective_from.asc()).all())
    provisions = (db.query(StatutoryProvision).filter_by(statute_id=st.id)
                  .order_by(StatutoryProvision.section_number.asc()).all())
    from app.db.models import Statute as _S
    rels = (db.query(StatuteRelationship).filter(
        (StatuteRelationship.from_statute_id == st.id)
        | (StatuteRelationship.to_statute_id == st.id)).all())
    def _rel_out(r):
        f = db.get(_S, r.from_statute_id)
        t = db.get(_S, r.to_statute_id)
        return {"id": r.id, "from": f.title if f else r.from_statute_id,
                "to": t.title if t else r.to_statute_id,
                "relationship_type": r.relationship_type, "basis": r.basis,
                "source_ref": r.source_ref,
                "verification_status": r.verification_status,
                "effective_date": r.effective_date}
    return {"statute": _statute_out(st),
            "versions": [{"id": v.id, "version_label": v.version_label,
                          "effective_from": v.effective_from, "effective_to": v.effective_to,
                          "amendment_source": v.amendment_source,
                          "commencement_notification": v.commencement_notification,
                          "verification_status": v.verification_status} for v in versions],
            "provisions": [{"id": p.id, "section_number": p.section_number,
                            "heading": p.heading,
                            "effective_from": p.effective_from,
                            "effective_to": p.effective_to} for p in provisions],
            "relationships": [_rel_out(r) for r in rels]}


def _provision_detail(db, p: StatutoryProvision) -> dict:
    st = db.get(Statute, p.statute_id)
    return {"id": p.id, "statute_id": p.statute_id,
            "statute_title": st.title if st else "",
            "statute_short": st.short_title if st else "",
            "section_number": p.section_number, "heading": p.heading,
            "provision_text": p.provision_text, "subsections": p.subsections or [],
            "commencement_date": p.commencement_date,
            "enactment_date": st.enactment_date if st else None,
            "effective_from": p.effective_from, "effective_to": p.effective_to,
            "amendment_history": p.amendment_history or [],
            "repeal_info": p.repeal_info,
            "official_source_ref": p.official_source_ref,
            "verification_status": p.verification_status,
            "is_fixture": p.is_fixture,
            "fixture_warning": "Fixture record — not a legal authority." if p.is_fixture else ""}


@router.get("/research/provisions")
def list_provisions(q: str = "", statute_ref: str = "", section: str = "",
                    page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.research.retrieval import search_provisions
    _ = user
    if not (q.strip() or statute_ref or section):
        rows = (db.query(StatutoryProvision)
                .order_by(StatutoryProvision.section_number.asc())
                .limit(per_page * page).all())
        total = db.query(StatutoryProvision).count()
        return {"total": total, "page": page, "per_page": per_page,
                "provisions": [_provision_detail(db, p)
                               for p in rows[(page - 1) * per_page: page * per_page]]}
    hits = search_provisions(db, q, {"statute_ref": statute_ref or None,
                                     "section": section or None}, limit=200)
    total = len(hits)
    out = []
    for h in hits[(page - 1) * per_page: page * per_page]:
        p = db.get(StatutoryProvision, h.meta["id"])
        if p:
            d = _provision_detail(db, p)
            d["matched_on"] = h.matched_on
            out.append(d)
    return {"total": total, "page": page, "per_page": per_page, "provisions": out}


@router.get("/research/provisions/as-of")
def provision_as_of(statute_ref: str = "", section: str = "", as_of: str = "",
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    _ = user
    if not statute_ref or not section or not as_of:
        raise AppError("validation_error", "statute_ref, section and as_of are required.", 422)
    from app.research.ingestion import resolve_provision_as_of
    prov, note = resolve_provision_as_of(db, statute_ref, section, as_of)
    return {"provision": prov or None, "resolution": note, "disclaimer": DISCLAIMER}


@router.get("/research/provisions/{provision_id}")
def provision_detail(provision_id: str, db: DbSession = Depends(get_db),
                     user: User = Depends(get_current_user)):
    _ = user
    p = db.get(StatutoryProvision, provision_id)
    if not p:
        raise AppError("not_found", "Provision not found.", 404)
    d = _provision_detail(db, p)
    judgments = []
    for j in db.query(Judgment).all():
        if any(section_match(p.section_number, s) for s in (j.statutes_cited or [])):
            judgments.append({"id": j.id, "case_title": j.case_title,
                              "court": j.court, "judgment_date": j.judgment_date,
                              "neutral_citation": j.neutral_citation})
            if len(judgments) >= 20:
                break
    return {**d, "related_judgments": judgments}


def section_match(section: str, cited: str) -> bool:
    import re
    return bool(re.search(rf"(?:s\.?|section)\s*{re.escape(section)}\b", (cited or "").lower()))


@router.get("/research/transitions")
def transitions(as_of: str = "", db: DbSession = Depends(get_db),
                user: User = Depends(get_current_user)):
    _ = user
    from app.research.ingestion import transition_context
    return {**transition_context(db, as_of or None), "disclaimer": DISCLAIMER}


# --------------------------------------------------------------- judgments ---

def _judgment_card(j: Judgment) -> dict:
    excerpt = ((j.full_text or "")[:300]).strip()
    return {"id": j.id, "case_title": j.case_title, "court": j.court,
            "court_level": j.court_level, "bench": j.bench,
            "case_number": j.case_number, "judgment_date": j.judgment_date,
            "neutral_citation": j.neutral_citation,
            "reported_citation": j.reported_citation,
            "statutes_cited": j.statutes_cited or [],
            "source_url": j.source_url, "source_type": j.source_type,
            "verification_status": j.verification_status,
            "verification_note": j.verification_note,
            "is_fixture": j.is_fixture,
            "fixture_warning": "Fixture record — not a legal authority." if j.is_fixture else "",
            "excerpt": excerpt}


@router.get("/research/judgments")
def list_judgments(q: str = "", court: str = "", court_level: str = "",
                   date_from: str = "", date_to: str = "", statute: str = "",
                   provision: str = "", citation: str = "",
                   verification_status: str = "",
                   page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.research.retrieval import search_judgments
    _ = user
    query = q.strip() or citation.strip()
    filters = {k: v for k, v in
               {"court": court, "court_level": court_level or None,
                "date_from": date_from or None, "date_to": date_to or None,
                "statute": statute or None, "provision": provision or None,
                "verification_status": verification_status or None}.items() if v}
    if not (query or filters):
        rows = (db.query(Judgment).order_by(Judgment.judgment_date.desc())
                .limit(per_page * page).all())
        total = db.query(Judgment).count()
        cards = [_judgment_card(j) for j in rows[(page - 1) * per_page: page * per_page]]
        return {"total": total, "page": page, "per_page": per_page,
                "judgments": cards, "disclaimer": DISCLAIMER}
    hits = search_judgments(db, query, filters, limit=200)
    seen: dict[str, dict] = {}
    for h in hits:
        if h.kind == "judgment" and h.meta.get("id") not in seen:
            j = db.get(Judgment, h.meta["id"])
            if j:
                card = _judgment_card(j)
                card["matched_on"] = h.matched_on
                card["methods"] = h.methods
                seen[h.meta["id"]] = card
    cards = list(seen.values())
    total = len(cards)
    return {"total": total, "page": page, "per_page": per_page,
            "judgments": cards[(page - 1) * per_page: page * per_page],
            "disclaimer": DISCLAIMER}


@router.get("/research/judgments/{judgment_id}")
def judgment_detail(judgment_id: str, db: DbSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    _ = user
    j = db.get(Judgment, judgment_id)
    if not j:
        raise AppError("not_found", "Judgment not found.", 404)
    paras = (db.query(JudgmentParagraph).filter_by(judgment_id=j.id)
             .order_by(JudgmentParagraph.created_at.asc()).all())
    from app.research.analysis import analyze_judgment
    analysis = analyze_judgment([{"id": p.id, "para_number": p.para_number,
                                 "para_text": p.para_text} for p in paras])
    edges = db.query(JudgmentCitation).filter_by(from_judgment_id=j.id).all()
    inbound = db.query(JudgmentCitation).filter_by(to_judgment_id=j.id).all()
    def _edge(e):
        tgt = db.get(Judgment, e.to_judgment_id) if e.to_judgment_id else None
        src = db.get(Judgment, e.from_judgment_id)
        return {"id": e.id,
                "from": src.case_title if src else e.from_judgment_id,
                "to": tgt.case_title if tgt else e.to_citation,
                "to_citation": e.to_citation,
                "relationship": e.relationship,
                "evidence_quote": e.evidence_quote,
                "verification_status": e.verification_status}
    topics = db.query(LegalTopic).all()
    props = db.query(LegalProposition).filter_by(judgment_id=j.id).all()
    return {"judgment": _judgment_card(j),
            "full_text_available": bool((j.full_text or "").strip()),
            "paragraphs": [{"id": p.id, "para_number": p.para_number,
                            "para_text": p.para_text, "source_page": p.source_page,
                            "extraction_method": p.extraction_method,
                            "extraction_confidence": p.extraction_confidence} for p in paras],
            "analysis": analysis,
            "citations_out": [_edge(e) for e in edges],
            "cited_by": [_edge(e) for e in inbound],
            "propositions": [{"id": p.id, "statement": p.statement,
                              "origin": p.origin,
                              "verification_status": p.verification_status,
                              "paragraph_id": p.paragraph_id,
                              "quote_text": p.quote_text} for p in props],
            "topics": [{"id": t.id, "name": t.name} for t in topics][:50],
            "disclaimer": DISCLAIMER}


@router.get("/research/judgments/{judgment_id}/paragraphs")
def judgment_paragraphs(judgment_id: str, q: str = "",
                        db: DbSession = Depends(get_db),
                        user: User = Depends(get_current_user)):
    _ = user
    j = db.get(Judgment, judgment_id)
    if not j:
        raise AppError("not_found", "Judgment not found.", 404)
    if not q.strip():
        paras = db.query(JudgmentParagraph).filter_by(judgment_id=j.id).all()
        return {"paragraphs": [{"id": p.id, "para_number": p.para_number,
                                "para_text": p.para_text[:2000],
                                "source_page": p.source_page} for p in paras]}
    from app.research.retrieval import search_paragraphs
    hits = search_paragraphs(db, j.id, q)
    return {"paragraphs": [{"id": h.meta["id"], "para_number": h.meta.get("para_number"),
                            "para_text": h.text, "matched_on": h.matched_on} for h in hits]}


@router.post("/research/judgments/{judgment_id}/precedent")
def add_precedent_edge(judgment_id: str, body: dict, request: Request,
                       db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    org_id = _org_of(db, user, body.get("organization_id"))
    j = db.get(Judgment, judgment_id)
    if not j:
        raise AppError("not_found", "Judgment not found.", 404)
    rel = (body.get("relationship") or "").upper()
    if rel not in PRECEDENT_RELATIONSHIPS:
        raise AppError("validation_error",
                       f"Unknown relationship '{rel}'. Use: {', '.join(PRECEDENT_RELATIONSHIPS)}.", 422)
    to_id = body.get("to_judgment_id") or None
    to_cite = (body.get("to_citation") or "").strip()
    if to_id and not db.get(Judgment, to_id):
        raise AppError("validation_error", "Unknown to_judgment_id.", 422)
    if not to_id and not to_cite:
        raise AppError("validation_error", "to_judgment_id or to_citation is required.", 422)
    from app.research.analysis import validate_precedent_edge
    quote = (body.get("evidence_quote") or "").strip()
    if not quote:
        raise AppError("validation_error",
                       "evidence_quote (verbatim judicial text) is required — edges are never inferred.", 422)
    verdict = validate_precedent_edge(quote, rel)
    existing = db.query(JudgmentCitation).filter_by(
        from_judgment_id=j.id, to_judgment_id=to_id,
        to_citation=to_cite, relationship=rel).first()
    if existing:
        return {"edge": {"id": existing.id, "relationship": existing.relationship,
                         "verification_status": existing.verification_status},
                "validation": verdict, "duplicate": True}
    e = JudgmentCitation(from_judgment_id=j.id, to_judgment_id=to_id,
                         to_citation=to_cite, relationship=rel,
                         evidence_quote=quote,
                         verification_status=verdict["verification"])
    db.add(e)
    db.flush()
    audit(db, user.id, "research.precedent.added", org_id=org_id,
          detail={"from": j.id, "relationship": rel, "verification": verdict["verification"]})
    db.commit()
    return {"edge": {"id": e.id, "relationship": e.relationship,
                     "verification_status": e.verification_status,
                     "evidence_quote": e.evidence_quote},
            "validation": verdict}


# ------------------------------------------------------------------ search ---

@router.get("/research/search")
def unified_search(q: str = "", kind: str = "", court_level: str = "",
                   date_from: str = "", date_to: str = "",
                   limit: int = Query(20, ge=1, le=50),
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.research.retrieval import (fuse_and_rank, search_judgments,
                                        search_provisions, search_statutes)
    _ = user
    if not q.strip():
        raise AppError("validation_error", "q is required.", 422)
    filters = {k: v for k, v in {"court_level": court_level or None,
                                 "date_from": date_from or None,
                                 "date_to": date_to or None}.items() if v}
    lists = []
    if kind in ("", "statute"):
        lists.append(search_statutes(db, q, {}, limit=limit))
    if kind in ("", "provision"):
        lists.append(search_provisions(db, q, {}, limit=limit))
    if kind in ("", "judgment"):
        try:
            from app.rag.embeddings import resolve_embedding
            provider, mid, dim = resolve_embedding()
            vec = provider.embed([q])[0] if provider else None
            if vec is not None and len(vec) != dim:
                vec = None
        except Exception:
            vec, mid, dim = None, "none", 0
        lists.append(search_judgments(db, q, filters, limit=limit,
                                      vec=vec, model_id=mid, dim=dim))
    ranked = fuse_and_rank(lists, limit=limit)
    return {"query": q, "total": len(ranked),
            "results": [{"key": h.key, "kind": h.kind, "title": h.title,
                         "text": h.text[:600], "meta": h.meta,
                         "matched_on": h.matched_on, "methods": h.methods,
                         "score": h.score} for h in ranked],
            "disclaimer": DISCLAIMER}


# ----------------------------------------------------------------- research ---

@router.post("/research/query", status_code=201)
def run_query(body: dict, request: Request,
              db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    question = (body.get("question") or "").strip()
    if not question:
        raise AppError("validation_error", "question is required.", 422)
    case_id = body.get("case_id") or None
    if case_id:
        case = require_case_access(db, case_id, user)
        org_id = case.organization_id
    else:
        org_id = _org_of(db, user, body.get("organization_id"))
    filters = body.get("filters") or {}
    if not isinstance(filters, dict):
        raise AppError("validation_error", "filters must be an object.", 422)
    from app.research.orchestrate import run_research
    report = run_research(db, org_id, user.id, question, case_id=case_id,
                          filters=filters, as_of=body.get("as_of"),
                          top_k=int(body.get("top_k") or 8))
    return {"report": report, "disclaimer": DISCLAIMER}


@router.get("/research/reports")
def list_reports(organization_id: str = "", case_id: str = "",
                 page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    if case_id:
        case = require_case_access(db, case_id, user)
        org_id = case.organization_id
        qq = db.query(LegalResearchReport).filter_by(case_id=case.id)
    else:
        org_id = _org_of(db, user, organization_id or None)
        qq = db.query(LegalResearchReport).filter_by(organization_id=org_id)
    total = qq.count()
    rows = (qq.order_by(LegalResearchReport.created_at.desc())
            .offset((page - 1) * per_page).limit(per_page).all())
    out = []
    for r in rows:
        qrow = db.get(LegalResearchQuery, r.query_id)
        out.append({"id": r.id, "query_id": r.query_id,
                    "question": qrow.question if qrow else "",
                    "case_id": r.case_id, "engine": r.engine,
                    "citations": len(r.citations or []),
                    "insufficient": not bool((r.citations or [])),
                    "research_timestamp": r.research_timestamp.isoformat()
                    if r.research_timestamp else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None})
    return {"total": total, "page": page, "per_page": per_page, "reports": out}


@router.get("/research/reports/{report_id}")
def get_report(report_id: str, db: DbSession = Depends(get_db),
               user: User = Depends(get_current_user)):
    r = db.get(LegalResearchReport, report_id)
    if not r:
        raise AppError("not_found", "Research report not found.", 404)
    if r.case_id:
        require_case_access(db, r.case_id, user)
    else:
        require_org_member(db, r.organization_id, user)
    qrow = db.get(LegalResearchQuery, r.query_id)
    return {"report": {"id": r.id, "query_id": r.query_id,
                       "organization_id": r.organization_id, "case_id": r.case_id,
                       "question": qrow.question if qrow else "",
                       "synthesis": r.synthesis, "sources": r.sources,
                       "passages": r.passages, "citations": r.citations,
                       "statutes_used": r.statutes_used,
                       "verification": r.verification,
                       "limitations": r.limitations, "gaps": r.gaps,
                       "engine": r.engine,
                       "research_timestamp": r.research_timestamp.isoformat()
                       if r.research_timestamp else None},
            "disclaimer": DISCLAIMER}


# ------------------------------------------------------------ case linking ---

@router.post("/cases/{case_id}/research/saved", status_code=201)
def save_authority(case_id: str, body: dict, request: Request,
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=30)
    case = require_case_access(db, case_id, user, edit=True)
    kind = (body.get("authority_kind") or "").strip()
    aid = (body.get("authority_id") or "").strip()
    if kind not in ("judgment", "statute", "provision", "report"):
        raise AppError("validation_error",
                       "authority_kind must be judgment|statute|provision|report.", 422)
    if not aid:
        raise AppError("validation_error", "authority_id is required.", 422)
    if kind == "judgment" and not db.get(Judgment, aid):
        raise AppError("validation_error", "Unknown judgment id.", 422)
    if kind == "statute" and not db.get(Statute, aid):
        raise AppError("validation_error", "Unknown statute id.", 422)
    if kind == "provision" and not db.get(StatutoryProvision, aid):
        raise AppError("validation_error", "Unknown provision id.", 422)
    if kind == "report":
        rep = db.get(LegalResearchReport, aid)
        if not rep or rep.organization_id != case.organization_id:
            raise AppError("validation_error", "Unknown research report.", 422)
    existing = db.query(CaseSavedAuthority).filter_by(
        case_id=case.id, authority_kind=kind, authority_id=aid).first()
    if existing:
        return {"saved": {"id": existing.id, "authority_kind": kind,
                           "authority_id": aid}, "duplicate": True}
    row = CaseSavedAuthority(organization_id=case.organization_id, case_id=case.id,
                             authority_kind=kind, authority_id=aid,
                             note=(body.get("note") or "")[:2000],
                             created_by=user.id)
    db.add(row)
    db.flush()
    audit(db, user.id, "research.authority.saved", org_id=case.organization_id,
          case_id=case.id, detail={"kind": kind, "authority_id": aid})
    db.commit()
    return {"saved": {"id": row.id, "authority_kind": kind, "authority_id": aid,
                      "note": row.note}, "duplicate": False,
            "note_warning": ("Saved authorities stay external to case evidence: "
                             "they are not facts or claims in this case.")}


@router.get("/cases/{case_id}/research/saved")
def list_saved(case_id: str, db: DbSession = Depends(get_db),
               user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    rows = (db.query(CaseSavedAuthority).filter_by(case_id=case.id)
            .order_by(CaseSavedAuthority.created_at.desc()).all())
    out = []
    for r in rows:
        title = ""
        if r.authority_kind == "judgment":
            j = db.get(Judgment, r.authority_id)
            title = j.case_title if j else "(removed judgment)"
        elif r.authority_kind == "statute":
            s = db.get(Statute, r.authority_id)
            title = s.title if s else "(removed statute)"
        elif r.authority_kind == "provision":
            p = db.get(StatutoryProvision, r.authority_id)
            st = db.get(Statute, p.statute_id) if p else None
            title = f"{st.short_title if st and st.short_title else ''} s.{p.section_number}" if p else "(removed provision)"
        elif r.authority_kind == "report":
            rep = db.get(LegalResearchReport, r.authority_id)
            qrow = db.get(LegalResearchQuery, rep.query_id) if rep else None
            title = (qrow.question[:120] if qrow else "") or "(research report)"
        out.append({"id": r.id, "authority_kind": r.authority_kind,
                    "authority_id": r.authority_id, "title": title,
                    "note": r.note,
                    "created_at": r.created_at.isoformat() if r.created_at else None})
    return {"saved": out, "total": len(out),
            "external_note": "External authorities — distinct from uploaded case evidence."}


@router.delete("/cases/{case_id}/research/saved/{saved_id}")
def unsave(case_id: str, saved_id: str, request: Request,
           db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    r = db.query(CaseSavedAuthority).filter_by(id=saved_id, case_id=case.id).first()
    if not r:
        raise AppError("not_found", "Saved authority not found.", 404)
    audit(db, user.id, "research.authority.removed", org_id=case.organization_id,
          case_id=case.id, detail={"kind": r.authority_kind, "authority_id": r.authority_id})
    db.delete(r)
    db.commit()
    return {"deleted": True}
