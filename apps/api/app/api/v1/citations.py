"""Phase 8 Citation Lab API: six-dimension verification + human review."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.api.v1.research import _org_of
from app.citation import DIMENSIONS, DISCLAIMER
from app.core.deps import (audit, csrf_check, get_current_user, rate_limit,
                           require_case_access, require_org_member)
from app.core.errors import AppError
from app.db.models import (CITATION_ACTIONS, CITATION_DIMENSIONS,
                           CITATION_OVERALL, CaseSavedAuthority, CitationCheck,
                           CitationCheckItem, CitationCheckVersion,
                           CitationDimensionResult, CitationMismatch,
                           CitationPropositionAssessment, CitationReviewDecision,
                           Document, DocumentPage, LegalReference,
                           LegalResearchReport, User)
from app.db.session import get_db

router = APIRouter(tags=["citations"])

EDIT_ROLES = ("owner", "admin", "member")


def _need_edit(db, user: User, org_id: str, case_id: str | None):
    if case_id:
        require_case_access(db, case_id, user, edit=True)
    else:
        require_org_member(db, org_id, user, roles=EDIT_ROLES)


def _check_case_org(db, check: CitationCheck, user: User):
    if check.case_id:
        require_case_access(db, check.case_id, user)
    else:
        require_org_member(db, check.organization_id, user)


def _check_out(c: CitationCheck) -> dict:
    return {"id": c.id, "organization_id": c.organization_id,
            "case_id": c.case_id, "source_kind": c.source_kind,
            "authority_kind": c.authority_kind,
            "overall_status": c.overall_status,
            "review_status": c.review_status,
            "fixture_backed": c.fixture_backed,
            "version_number": c.version_number,
            "submitted_text": (c.submitted_text or "")[:300],
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None}


def _item_out(i: CitationCheckItem) -> dict:
    return {"id": i.id, "item_index": i.item_index,
            "char_start": i.char_start, "char_end": i.char_end,
            "page_number": i.page_number,
            "submitted_quote": i.submitted_quote, "parsed": i.parsed or {},
            "authority_kind": i.authority_kind, "authority_id": i.authority_id,
            "overall_status": i.overall_status,
            "review_status": i.review_status}


def _current_rows(db, check_id: str, version: int, item_id: str | None = None):
    q = db.query(CitationDimensionResult).filter_by(
        check_id=check_id, version_number=version)
    if item_id:
        q = q.filter_by(item_id=item_id)
    return q.order_by(CitationDimensionResult.dimension.asc()).all()


def _dim_out(r: CitationDimensionResult) -> dict:
    return {"id": r.id, "item_id": r.item_id, "dimension": r.dimension,
            "outcome": r.outcome, "explanation": r.explanation,
            "evidence": r.evidence or {}, "confidence": r.confidence,
            "method": r.method, "provider": r.provider,
            "review_status": r.review_status,
            "verified_at": r.verified_at.isoformat() if r.verified_at else None}


# ------------------------------------------------------------------ create ---

@router.post("/citations/checks", status_code=201)
def create_check(body: dict, request: Request,
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    from app.citation import parse as CP
    from app.citation import verify as V
    case_id = body.get("case_id") or None
    if case_id:
        case = require_case_access(db, case_id, user, edit=True)
        org_id = case.organization_id
    else:
        org_id = _org_of(db, user, body.get("organization_id"))
        require_org_member(db, org_id, user, roles=EDIT_ROLES)
    parsed = CP.normalize_manual(body.get("citation") or {})
    kind = CP.kind_of(parsed, (body.get("authority_kind") or "judgment"))
    check = V.create_check(
        db, org_id=org_id, user_id=user.id, source_kind="manual",
        submitted_text=body.get("submitted_text") or "",
        parsed=parsed, proposition=body.get("proposition") or "",
        quotation=body.get("quotation") or "", authority_kind=kind,
        case_id=case_id, report_id=body.get("report_id") or None)
    res = V.run_all(db, check, user.id, trigger="create")
    audit(db, user.id, "citation.check.created", org_id=org_id, case_id=case_id,
          detail={"check_id": check.id, "overall": res["overall_status"]})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check), "run": res, "disclaimer": DISCLAIMER}


@router.post("/citations/parse")
def parse_text(body: dict, request: Request,
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=30)
    from app.citation import parse as CP
    text = (body.get("text") or "")
    if not text.strip():
        raise AppError("validation_error", "text is required.", 422)
    if len(text) > 60000:
        raise AppError("validation_error", "text exceeds 60000 characters.", 422)
    _ = db, user
    found = CP.extract_all(text)
    return {"total": len(found), "citations": found,
            "original_preserved": True}


@router.post("/citations/checks/from-text", status_code=201)
def check_from_text(body: dict, request: Request,
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=15)
    from app.citation import parse as CP
    from app.citation import verify as V
    text = (body.get("text") or "")
    if not text.strip():
        raise AppError("validation_error", "text is required.", 422)
    if len(text) > 60000:
        raise AppError("validation_error", "text exceeds 60000 characters.", 422)
    case_id = body.get("case_id") or None
    if case_id:
        case = require_case_access(db, case_id, user, edit=True)
        org_id = case.organization_id
    else:
        org_id = _org_of(db, user, body.get("organization_id"))
        require_org_member(db, org_id, user, roles=EDIT_ROLES)
    found = CP.extract_all(text)
    if not found:
        raise AppError("validation_error", "No recognizable citations in the supplied text.", 422)
    items = [{"char_start": f["char_start"], "char_end": f["char_end"],
              "submitted_quote": "",
              "parsed": f["parsed"],
              "kind": f["kind"]} for f in found]
    check = V.create_check(
        db, org_id=org_id, user_id=user.id, source_kind="text",
        submitted_text=text[:8000], parsed={"extracted": len(found)},
        proposition=body.get("proposition") or "",
        quotation=body.get("quotation") or "", authority_kind="judgment",
        case_id=case_id, items=items)
    res = V.run_all(db, check, user.id, trigger="create")
    audit(db, user.id, "citation.check.created", org_id=org_id, case_id=case_id,
          detail={"check_id": check.id, "source_kind": "text",
                  "extracted": len(found), "overall": res["overall_status"]})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check), "run": res,
            "extracted": found, "disclaimer": DISCLAIMER}


@router.post("/citations/checks/from-document", status_code=201)
def check_from_document(body: dict, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=15)
    from app.api.v1.intelligence import _latest_run_ids
    from app.citation import parse as CP
    from app.citation import verify as V
    case_id = (body.get("case_id") or "").strip()
    document_id = (body.get("document_id") or "").strip()
    if not case_id or not document_id:
        raise AppError("validation_error", "case_id and document_id are required.", 422)
    case = require_case_access(db, case_id, user, edit=True)
    doc = db.query(Document).filter_by(id=document_id, case_id=case.id).first()
    if not doc:
        raise AppError("not_found", "Document not found in this case.", 404)
    items: list[dict] = []
    # Phase 3 legal references carry page provenance already
    run_ids = _latest_run_ids(db, case.id)
    if run_ids:
        refs = db.query(LegalReference).filter(
            LegalReference.case_id == case.id,
            LegalReference.document_id == doc.id,
            LegalReference.extraction_run_id.in_(run_ids)).all()
        for r in refs:
            parsed = {"case_title": (r.case_name or "").strip(),
                      "citation": (r.citation_string or "").strip(),
                      "statute_title": (r.act_name or "").strip(),
                      "section": (r.provision or "").strip()}
            if not any(parsed.values()):
                continue
            items.append({"page_number": r.page_number,
                          "submitted_quote": (r.exact_text or "")[:2000],
                          "parsed": {k: v for k, v in parsed.items() if v},
                          "kind": CP.kind_of(parsed)})
    # free-text extraction over processed pages
    pages = db.query(DocumentPage).filter_by(document_id=doc.id).order_by(
        DocumentPage.page_number.asc()).all()
    seen_spans: set[tuple] = set()
    for p in pages[:50]:
        for f in CP.extract_all((p.extracted_text or "")[:12000]):
            key = (f["matched_text"], p.page_number)
            if key in seen_spans:
                continue
            seen_spans.add(key)
            items.append({"page_number": p.page_number,
                          "char_start": f["char_start"], "char_end": f["char_end"],
                          "submitted_quote": "",
                          "parsed": f["parsed"], "kind": f["kind"]})
    if not items:
        raise AppError("validation_error",
                       "No recognizable citations in this document (processed text or extracted references).", 422)
    check = V.create_check(
        db, org_id=case.organization_id, user_id=user.id, source_kind="document",
        submitted_text=f"{doc.original_filename} ({len(items)} citation(s))",
        parsed={"document_id": doc.id, "extracted": len(items)},
        proposition=body.get("proposition") or "",
        quotation=body.get("quotation") or "", authority_kind="judgment",
        case_id=case.id, document_id=doc.id, items=items[:60])
    res = V.run_all(db, check, user.id, trigger="create")
    audit(db, user.id, "citation.check.created", org_id=case.organization_id,
          case_id=case.id,
          detail={"check_id": check.id, "source_kind": "document",
                  "document_id": doc.id, "overall": res["overall_status"]})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check), "run": res,
            "document": {"id": doc.id, "name": doc.original_filename},
            "disclaimer": DISCLAIMER}


@router.post("/citations/checks/from-report", status_code=201)
def check_from_report(body: dict, request: Request,
                      db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=15)
    from app.citation import parse as CP
    from app.citation import verify as V
    report_id = (body.get("report_id") or "").strip()
    if not report_id:
        raise AppError("validation_error", "report_id is required.", 422)
    rep = db.query(LegalResearchReport).filter_by(id=report_id).first()
    if not rep:
        raise AppError("not_found", "Research report not found.", 404)
    if rep.case_id:
        case = require_case_access(db, rep.case_id, user, edit=True)
        org_id = case.organization_id
        case_id = case.id
    else:
        require_org_member(db, rep.organization_id, user)
        _need_edit(db, user, rep.organization_id, None)
        org_id, case_id = rep.organization_id, None
    items = []
    for c in (rep.citations or [])[:40]:
        meta = c.get("meta") or {}
        parsed = {"case_title": (c.get("title") or "").strip(),
                  "citation": str(meta.get("neutral_citation") or meta.get("reported_citation") or ""),
                  "section": str(meta.get("section") or ""),
                  "statute_title": str(meta.get("statute_title") or "")}
        if not any(parsed.values()):
            continue
        items.append({"submitted_quote": (c.get("quote") or "")[:2000],
                      "parsed": {k: v for k, v in parsed.items() if v},
                      "kind": CP.kind_of(parsed, c.get("kind") or "judgment")})
    if not items:
        raise AppError("validation_error", "Report has no citations to verify.", 422)
    check = V.create_check(
        db, org_id=org_id, user_id=user.id, source_kind="report",
        submitted_text=f"report {rep.id} ({len(items)} citation(s))",
        parsed={"report_id": rep.id, "extracted": len(items)},
        proposition=body.get("proposition") or "",
        quotation=body.get("quotation") or "", authority_kind="judgment",
        case_id=case_id, report_id=rep.id, items=items)
    res = V.run_all(db, check, user.id, trigger="create")
    audit(db, user.id, "citation.check.created", org_id=org_id, case_id=case_id,
          detail={"check_id": check.id, "source_kind": "report",
                  "report_id": rep.id, "overall": res["overall_status"]})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check), "run": res, "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------- overview ---

@router.get("/citations/checks")
def list_checks(organization_id: str = "", case_id: str = "",
                status: str = "", review: str = "",
                page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    if status and status not in CITATION_OVERALL:
        raise AppError("validation_error", f"Unknown status '{status}'.", 422)
    if case_id:
        case = require_case_access(db, case_id, user)
        q = db.query(CitationCheck).filter_by(case_id=case.id)
        org_id = case.organization_id
    else:
        org_id = _org_of(db, user, organization_id or None)
        q = db.query(CitationCheck).filter_by(organization_id=org_id)
    counts: dict[str, int] = {}
    for s in CITATION_OVERALL:
        counts[s] = q.filter(CitationCheck.overall_status == s).count()
    pending = q.filter(CitationCheck.review_status == "PENDING_REVIEW").count()
    if status:
        q = q.filter(CitationCheck.overall_status == status)
    if review:
        q = q.filter(CitationCheck.review_status == review)
    total = q.count()
    rows = q.order_by(CitationCheck.updated_at.desc()).offset(
        (page - 1) * per_page).limit(per_page).all()
    return {"total": total, "page": page, "per_page": per_page,
            "counts": counts, "pending_reviews": pending,
            "source_unavailable": counts.get("SOURCE_UNAVAILABLE", 0),
            "checks": [_check_out(c) for c in rows],
            "note": "Workflow counts, not legal accuracy or success scores."}


@router.get("/cases/{case_id}/citations")
def case_checks(case_id: str,
                page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    q = db.query(CitationCheck).filter_by(case_id=case.id)
    total = q.count()
    rows = q.order_by(CitationCheck.updated_at.desc()).offset(
        (page - 1) * per_page).limit(per_page).all()
    return {"total": total, "page": page, "per_page": per_page,
            "checks": [_check_out(c) for c in rows]}


# ----------------------------------------------------------------- detail ---

def _detail(db, check: CitationCheck) -> dict:
    items = db.query(CitationCheckItem).filter_by(check_id=check.id).order_by(
        CitationCheckItem.item_index.asc()).all()
    rows = db.query(CitationDimensionResult).filter_by(
        check_id=check.id, version_number=check.version_number).all()
    by_item: dict[str | None, list[dict]] = {}
    for r in rows:
        by_item.setdefault(r.item_id, []).append(_dim_out(r))
    for v in by_item.values():
        order = {d: n for n, d in enumerate(DIMENSIONS)}
        v.sort(key=lambda d: order.get(d["dimension"], 99))
    mism = db.query(CitationMismatch).filter_by(
        check_id=check.id, version_number=check.version_number).all()
    assesses = db.query(CitationPropositionAssessment).filter_by(
        check_id=check.id, version_number=check.version_number).all()
    return {"check": _check_out(check),
            "submitted": {"text": check.submitted_text,
                          "parsed": check.parsed or {},
                          "proposition": check.supplied_proposition,
                          "quotation": check.supplied_quotation},
            "snapshots": check.snapshots or {},
            "items": [{**_item_out(i),
                       "dimensions": by_item.get(i.id, []),
                       "mismatches": [{"field": m.field, "supplied": m.supplied,
                                       "retrieved": m.retrieved, "kind": m.kind,
                                       "dimension": m.dimension}
                                      for m in mism if m.item_id == i.id],
                       "assessment": next(({"assessment": a.assessment,
                                            "reasoning": a.reasoning,
                                            "supporting_passages": a.supporting_passages,
                                            "contradicting_passages": a.contradicting_passages,
                                            "qualifications": a.qualifications,
                                            "origin_label": a.origin_label,
                                            "confidence": a.confidence,
                                            "method": a.method}
                                           for a in assesses if a.item_id == i.id), None)}
                      for i in items],
            "check_level_dimensions": by_item.get(None, []),
            "versions_total": db.query(CitationCheckVersion).filter_by(
                check_id=check.id).count()}


@router.get("/citations/checks/{check_id}")
def get_check(check_id: str, db: DbSession = Depends(get_db),
              user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    return {**_detail(db, check), "disclaimer": DISCLAIMER}


@router.get("/citations/checks/{check_id}/dimensions")
def get_dimensions(check_id: str, item_id: str = "",
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    return {"check_id": check.id, "version": check.version_number,
            "overall_status": check.overall_status,
            "dimensions": [_dim_out(r) for r in _current_rows(
                db, check.id, check.version_number, item_id or None)]}


@router.get("/citations/checks/{check_id}/candidates")
def get_candidates(check_id: str, item_id: str = "",
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.citation import resolve as R
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    items = db.query(CitationCheckItem).filter_by(check_id=check.id)
    if item_id:
        items = items.filter_by(id=item_id)
    out = []
    for i in items.all():
        try:
            res = R.resolve(db, dict(i.parsed or {}), i.authority_kind or "judgment")
        except Exception as e:
            res = {"status": "error", "candidates": [], "selected": None,
                   "error": f"{type(e).__name__}"}
        out.append({"item_id": i.id, "status": res.get("status"),
                    "selected": res.get("selected"),
                    "candidates": res.get("candidates", [])})
    return {"check_id": check.id, "items": out,
            "note": "Candidates are shown for human selection; nothing is auto-substituted."}


@router.get("/citations/checks/{check_id}/quote")
def get_quote(check_id: str, item_id: str = "",
              db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    rows = _current_rows(db, check.id, check.version_number, item_id or None)
    row = next((r for r in rows if r.dimension == "QUOTATION"), None)
    items = db.query(CitationCheckItem).filter_by(check_id=check.id)
    if item_id:
        items = items.filter_by(id=item_id)
    first = items.first()
    supplied = (first.submitted_quote if first else "") or check.supplied_quotation or ""
    return {"check_id": check.id,
            "submitted_quotation": supplied,
            "comparison": row.evidence if row else {},
            "outcome": row.outcome if row else "NOT_EVALUATED",
            "explanation": row.explanation if row else "Quotation was not evaluated."}


@router.get("/citations/checks/{check_id}/proposition")
def get_proposition(check_id: str, item_id: str = "",
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    rows = _current_rows(db, check.id, check.version_number, item_id or None)
    row = next((r for r in rows if r.dimension == "PROPOSITION"), None)
    assesses = db.query(CitationPropositionAssessment).filter_by(
        check_id=check.id, version_number=check.version_number)
    if item_id:
        assesses = assesses.filter_by(item_id=item_id)
    a = assesses.first()
    return {"check_id": check.id,
            "supplied_proposition": check.supplied_proposition,
            "assessment": a.assessment if a else (row.outcome if row else "NOT_EVALUATED"),
            "reasoning": a.reasoning if a else (row.explanation if row else ""),
            "supporting_passages": (a.supporting_passages if a else []),
            "contradicting_passages": (a.contradicting_passages if a else []),
            "qualifications": (a.qualifications if a else []),
            "origin_label": (a.origin_label if a else ""),
            "dimension_evidence": row.evidence if row else {}}


# ------------------------------------------------------------------ rerun ---

@router.post("/citations/checks/{check_id}/rerun")
def rerun(body: dict, check_id: str, request: Request,
          db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.citation import verify as V
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    csrf_check(request)
    rate_limit(request, limit=15)
    _need_edit(db, user, check.organization_id, check.case_id)
    dims = body.get("dimensions") or []
    if not isinstance(dims, list):
        raise AppError("validation_error", "dimensions must be a list.", 422)
    only = {d.upper() for d in dims if isinstance(d, str)}
    unknown = only - set(CITATION_DIMENSIONS)
    if unknown:
        raise AppError("validation_error",
                       f"Unknown dimension(s): {', '.join(sorted(unknown))}.", 422)
    res = V.run_all(db, check, user.id, only or None, trigger="rerun")
    audit(db, user.id, "citation.check.rerun", org_id=check.organization_id,
          case_id=check.case_id,
          detail={"check_id": check.id, "dimensions": sorted(only) or "all",
                  "overall": res["overall_status"]})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check), "run": res}


# ------------------------------------------------------------------ review ---

@router.post("/citations/checks/{check_id}/review", status_code=201)
def review(check_id: str, body: dict, request: Request,
           db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    csrf_check(request)
    rate_limit(request, limit=20)
    _need_edit(db, user, check.organization_id, check.case_id)
    action = (body.get("action") or "").strip().lower()
    if action not in CITATION_ACTIONS:
        raise AppError("validation_error",
                       f"action must be one of {', '.join(CITATION_ACTIONS)}.", 422)
    item_id = body.get("item_id") or None
    if item_id and not db.query(CitationCheckItem).filter_by(
            id=item_id, check_id=check.id).first():
        raise AppError("validation_error", "Unknown item_id for this check.", 422)
    dimension = (body.get("dimension") or "").strip().upper() or None
    if dimension and dimension not in CITATION_DIMENSIONS:
        raise AppError("validation_error", f"Unknown dimension '{dimension}'.", 422)
    corrected = body.get("corrected_citation") or {}
    if not isinstance(corrected, dict):
        raise AppError("validation_error", "corrected_citation must be an object.", 422)
    dec = CitationReviewDecision(
        check_id=check.id, item_id=item_id, action=action,
        dimension=dimension, note=(body.get("note") or "")[:4000],
        corrected_citation=corrected, reviewer_id=user.id)
    db.add(dec)
    status_map = {"accept": "ACCEPTED", "reject": "REJECTED",
                  "correct": "CORRECTED", "needs_research": "NEEDS_RESEARCH"}
    if item_id:
        item = db.get(CitationCheckItem, item_id)
        item.review_status = status_map[action]
    else:
        check.review_status = status_map[action]
    audit(db, user.id, "citation.check.reviewed", org_id=check.organization_id,
          case_id=check.case_id,
          detail={"check_id": check.id, "item_id": item_id, "action": action,
                  "dimension": dimension, "automated_preserved": True})
    db.commit()
    db.refresh(check)
    return {"decision": {"id": dec.id, "action": dec.action,
                         "dimension": dec.dimension, "note": dec.note,
                         "reviewer_id": dec.reviewer_id,
                         "created_at": dec.created_at.isoformat() if dec.created_at else None},
            "check": _check_out(check)}


@router.get("/citations/checks/{check_id}/reviews")
def review_history(check_id: str, db: DbSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    rows = db.query(CitationReviewDecision).filter_by(check_id=check.id).order_by(
        CitationReviewDecision.created_at.asc()).all()
    return {"check_id": check.id, "total": len(rows),
            "decisions": [{"id": d.id, "item_id": d.item_id, "action": d.action,
                           "dimension": d.dimension, "note": d.note,
                           "corrected_citation": d.corrected_citation,
                           "reviewer_id": d.reviewer_id,
                           "created_at": d.created_at.isoformat() if d.created_at else None}
                          for d in rows],
            "automated_results_preserved": True}


@router.get("/citations/checks/{check_id}/versions")
def version_history(check_id: str, db: DbSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    _check_case_org(db, check, user)
    rows = db.query(CitationCheckVersion).filter_by(check_id=check.id).order_by(
        CitationCheckVersion.version_number.asc()).all()
    return {"check_id": check.id, "current_version": check.version_number,
            "versions": [{"version_number": v.version_number,
                          "overall_status": v.overall_status,
                          "trigger": v.trigger,
                          "results_snapshot": v.results_snapshot,
                          "created_at": v.created_at.isoformat() if v.created_at else None}
                         for v in rows]}


# ------------------------------------------------------------------- link ---

@router.patch("/citations/checks/{check_id}/link")
def link_case(check_id: str, body: dict, request: Request,
              db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    csrf_check(request)
    rate_limit(request, limit=15)
    case_id = (body.get("case_id") or "").strip() or None
    _need_edit(db, user, check.organization_id, check.case_id or case_id)
    if case_id:
        case = require_case_access(db, case_id, user)
        if case.organization_id != check.organization_id:
            raise AppError("validation_error",
                           "Case belongs to a different organization.", 422)
        check.case_id = case.id
    else:
        if check.case_id:
            require_case_access(db, check.case_id, user, edit=True)
        check.case_id = None
    audit(db, user.id, "citation.check.linked", org_id=check.organization_id,
          case_id=check.case_id, detail={"check_id": check.id})
    db.commit()
    db.refresh(check)
    return {"check": _check_out(check)}


@router.post("/citations/checks/{check_id}/save-authority", status_code=201)
def save_authority(check_id: str, body: dict, request: Request,
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    check = db.get(CitationCheck, check_id)
    if not check:
        raise AppError("not_found", "Citation check not found.", 404)
    csrf_check(request)
    rate_limit(request, limit=15)
    case_id = (body.get("case_id") or check.case_id or "").strip()
    if not case_id:
        raise AppError("validation_error", "case_id is required.", 422)
    case = require_case_access(db, case_id, user, edit=True)
    if case.organization_id != check.organization_id:
        raise AppError("validation_error", "Case belongs to a different organization.", 422)
    item_id = body.get("item_id") or None
    if item_id:
        item = db.query(CitationCheckItem).filter_by(id=item_id, check_id=check.id).first()
        if not item:
            raise AppError("validation_error", "Unknown item_id for this check.", 422)
        authority_id, kind = item.authority_id, item.authority_kind
    else:
        first = db.query(CitationCheckItem).filter_by(check_id=check.id).order_by(
            CitationCheckItem.item_index.asc()).first()
        authority_id, kind = (first.authority_id, first.authority_kind) if first else (None, "judgment")
    if not authority_id:
        raise AppError("validation_error",
                       "No resolved authority to save — existence verification did not resolve.", 422)
    if kind not in ("judgment", "statute"):
        raise AppError("validation_error", "Only judgment/statute authorities can be saved.", 422)
    existing = db.query(CaseSavedAuthority).filter_by(
        case_id=case.id, authority_kind=kind, authority_id=authority_id).first()
    if existing:
        return {"saved": {"id": existing.id, "authority_kind": kind,
                           "authority_id": authority_id}, "duplicate": True}
    row = CaseSavedAuthority(organization_id=case.organization_id, case_id=case.id,
                             authority_kind=kind, authority_id=authority_id,
                             note=(f"Saved from Citation Lab check {check.id} "
                                   f"({check.overall_status}).")[:2000],
                             created_by=user.id)
    db.add(row)
    db.flush()
    audit(db, user.id, "research.authority.saved", org_id=case.organization_id,
          case_id=case.id,
          detail={"kind": kind, "authority_id": authority_id,
                  "via": "citation_check", "check_id": check.id,
                  "check_status": check.overall_status})
    db.commit()
    return {"saved": {"id": row.id, "authority_kind": kind,
                      "authority_id": authority_id}, "duplicate": False,
            "check_status": check.overall_status,
            "note_warning": ("Saved authority is not case evidence, and verification "
                             "of the citation is not endorsement of any claim.")}
