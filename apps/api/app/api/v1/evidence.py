"""Phase 6 evidence mapping API: versioned claim↔evidence snapshots, review, manual links."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import (
    EVIDENCE_LINK_TYPES,
    EVIDENCE_ORIGINS,
    GRAPH_REVIEW,
    ContradictionCandidate,
    Document,
    EvidenceLink,
    EvidenceLinkOverride,
    EvidenceManualLink,
    EvidenceMapVersion,
    EvidenceReference,
    ExtractedClaim,
    FinancialRecord,
    User,
)
from app.db.session import get_db
from app.evidence.mapping import _latest_run_ids, _overlap, compute_evidence_stale, link_key_for
from app.evidence.schemas import EvidenceManualLinkIn, EvidenceRegenerateIn, EvidenceReviewIn, coverage_for, coverage_label

router = APIRouter(tags=["evidence"])


def _doc_names(db: DbSession, case_id: str) -> dict[str, str]:
    return {d.id: d.original_filename for d in db.query(Document).filter_by(case_id=case_id).all()}


def _version_out(db: DbSession, v: EvidenceMapVersion, stale: bool | None = None) -> dict:
    if stale is None:
        stale = compute_evidence_stale(db, v.case_id, v) if v.status in ("CURRENT", "STALE") else False
    return {"id": v.id, "case_id": v.case_id, "version_number": v.version_number,
            "status": "STALE" if (stale and v.status == "CURRENT") else v.status,
            "stale": bool(stale), "run_ids": v.run_ids or [], "document_ids": v.document_ids or [],
            "claim_count": v.claim_count, "link_count": v.link_count, "stats": v.stats or {},
            "error_message": v.error_message,
            "created_at": v.created_at.isoformat() if v.created_at else None,
            "updated_at": v.updated_at.isoformat() if v.updated_at else None}


def _current(db: DbSession, case_id: str) -> EvidenceMapVersion | None:
    return (db.query(EvidenceMapVersion).filter_by(case_id=case_id)
            .filter(EvidenceMapVersion.status.in_(("CURRENT", "STALE")))
            .order_by(EvidenceMapVersion.version_number.desc()).first())


def _resolve_version(db: DbSession, case_id: str, version_id: str | None) -> EvidenceMapVersion:
    if version_id:
        v = db.query(EvidenceMapVersion).filter_by(id=version_id, case_id=case_id).first()
        if not v:
            raise AppError("not_found", "Evidence map version not found.", 404)
        return v
    v = _current(db, case_id)
    if not v:
        v = (db.query(EvidenceMapVersion).filter_by(case_id=case_id)
             .order_by(EvidenceMapVersion.version_number.desc()).first())
    if not v:
        raise AppError("not_found", "No evidence map for this case yet. Generate the evidence map.", 404)
    return v


def _link_out(lnk: EvidenceLink, names: dict[str, str]) -> dict:
    return {"id": lnk.id, "version_id": lnk.version_id, "link_key": lnk.link_key,
            "claim_id": lnk.claim_id, "evidence_ref_id": lnk.evidence_ref_id,
            "evidence_kind": lnk.provenance.get("evidence_kind", "evidence") if lnk.provenance else "evidence",
            "relationship_type": lnk.relationship_type, "direction": lnk.direction,
            "origin": lnk.origin, "confidence": lnk.confidence,
            "review_status": lnk.review_status, "reviewed_by": lnk.reviewed_by,
            "reviewed_at": lnk.reviewed_at.isoformat() if lnk.reviewed_at else None,
            "reviewer_note": lnk.reviewer_note,
            "document_id": lnk.document_id,
            "document_name": names.get(lnk.document_id or "", ""),
            "page_number": lnk.page_number, "quote_text": lnk.quote_text,
            "provenance": lnk.provenance or {},
            "claim_node_key": lnk.claim_node_key, "evidence_node_key": lnk.evidence_node_key,
            "created_at": lnk.created_at.isoformat() if lnk.created_at else None}


def _claim_snapshot(db: DbSession, claim_id: str) -> dict | None:
    c = db.query(ExtractedClaim).filter_by(id=claim_id).first()
    if not c:
        return None
    return {"id": c.id, "title": c.title, "description": c.description,
            "claimant": c.claimant, "opposing_party": c.opposing_party,
            "claim_kind": c.claim_kind, "relief_requested": (c.relief_requested or "")[:500],
            "document_id": c.document_id, "page_number": c.page_number,
            "quote_text": c.quote_text, "extraction_run_id": c.extraction_run_id,
            "confidence": c.confidence, "review_status": c.review_status}


def _evidence_snapshot(db: DbSession, kind: str, ref_id: str) -> dict | None:
    if kind == "financial":
        f = db.query(FinancialRecord).filter_by(id=ref_id).first()
        if not f:
            return None
        return {"id": f.id, "kind": "financial", "label": f.amount_text,
                "description": f.quote_text or f.amount_text, "evidence_type": f.fin_category,
                "exhibit_ref": "", "related_party": " ".join(p for p in [f.payer, f.payee] if p),
                "presence": "mentioned", "payment_status": f.payment_status,
                "document_id": f.document_id, "page_number": f.page_number,
                "quote_text": f.quote_text or f.amount_text, "extraction_run_id": f.extraction_run_id,
                "confidence": f.confidence, "review_status": f.review_status}
    e = db.query(EvidenceReference).filter_by(id=ref_id).first()
    if not e:
        return None
    return {"id": e.id, "kind": "evidence", "label": e.exhibit_ref or e.description,
            "description": e.description, "evidence_type": e.evidence_type,
            "exhibit_ref": e.exhibit_ref, "related_party": e.related_party,
            "presence": e.evidence_presence,
            "document_id": e.document_id, "page_number": e.page_number,
            "quote_text": e.quote_text or e.description, "extraction_run_id": e.extraction_run_id,
            "confidence": e.confidence, "review_status": e.review_status}


def _check_id(db: DbSession, case_id: str, doc_id: str | None):
    if doc_id and not db.query(Document).filter_by(id=doc_id, case_id=case_id).first():
        raise AppError("validation_error", "Unknown document_id for this case.", 422)


def _coverage_map(db: DbSession, v: EvidenceMapVersion, claim_ids: list[str]) -> dict[str, str]:
    rows = db.query(EvidenceLink).filter_by(version_id=v.id).all()
    by_claim: dict[str, list] = {}
    for r in rows:
        by_claim.setdefault(r.claim_id, []).append(
            {"relationship_type": r.relationship_type, "origin": r.origin,
             "review_status": r.review_status})
    return {cid: coverage_for(by_claim.get(cid, [])) for cid in claim_ids}


@router.get("/cases/{case_id}/evidence/overview")
def evidence_overview(case_id: str, db: DbSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    v = _current(db, case.id)
    versions_total = db.query(EvidenceMapVersion).filter_by(case_id=case.id).count()
    if not v:
        latest_failed = (db.query(EvidenceMapVersion).filter_by(case_id=case.id)
                         .order_by(EvidenceMapVersion.version_number.desc()).first())
        return {"version": _version_out(db, latest_failed) if latest_failed else None,
                "stale": False, "versions_total": versions_total, "coverage": {},
                "pending_reviews": 0, "manual_links": 0,
                "documents": [{"id": d.id, "name": d.original_filename}
                              for d in db.query(Document).filter_by(case_id=case.id).all()],
                "hint": "No evidence map yet. Generate it from extracted intelligence."}
    stale = compute_evidence_stale(db, case.id, v)
    cov = _coverage_map(db, v, [c.id for c in
                                db.query(ExtractedClaim).filter(
                                    ExtractedClaim.extraction_run_id.in_(_latest_run_ids(db, case.id))).all()])
    counts: dict[str, int] = {}
    for s in cov.values():
        counts[s] = counts.get(s, 0) + 1
    pending = db.query(EvidenceLink).filter_by(version_id=v.id).filter(
        EvidenceLink.review_status.in_(("PENDING_REVIEW", "NEEDS_CLARIFICATION"))).count()
    manual = db.query(EvidenceManualLink).filter_by(case_id=case.id, status="ACTIVE").count()
    return {"version": _version_out(db, v, stale), "stale": stale,
            "versions_total": versions_total,
            "coverage": counts, "coverage_labels": {k: coverage_label(k) for k in counts},
            "pending_reviews": pending, "manual_links": manual,
            "documents": [{"id": d.id, "name": d.original_filename}
                          for d in db.query(Document).filter_by(case_id=case.id).all()],
            "hint": "SUPPORTS/CHALLENGES describe how a source may relate to a claim — never legal truth."}


@router.get("/cases/{case_id}/evidence/map")
def evidence_map(case_id: str, version_id: str = "", claim_id: str = "",
                 relationship_type: str = "", origin: str = "", review_status: str = "",
                 document_id: str = "", q: str = "",
                 page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if relationship_type and relationship_type not in EVIDENCE_LINK_TYPES:
        raise AppError("validation_error", f"Unknown relationship_type '{relationship_type}'.", 422)
    if origin and origin not in EVIDENCE_ORIGINS:
        raise AppError("validation_error", f"Unknown origin '{origin}'.", 422)
    if review_status and review_status not in GRAPH_REVIEW:
        raise AppError("validation_error", f"Unknown review_status '{review_status}'.", 422)
    _check_id(db, case.id, document_id or None)
    v = _resolve_version(db, case.id, version_id or None)
    run_ids = _latest_run_ids(db, case.id)
    claims = db.query(ExtractedClaim).filter(ExtractedClaim.extraction_run_id.in_(run_ids)) \
        .order_by(ExtractedClaim.created_at.asc()).all() if run_ids else []
    if claim_id:
        claims = [c for c in claims if c.id == claim_id]
    if q:
        qn = q.lower()
        claims = [c for c in claims if qn in ((c.title or "") + " " + (c.description or "")).lower()]
    total = len(claims)
    page_claims = claims[(page - 1) * per_page: page * per_page]
    names = _doc_names(db, case.id)
    cov = _coverage_map(db, v, [c.id for c in page_claims])
    out = []
    for c in page_claims:
        lq = db.query(EvidenceLink).filter_by(version_id=v.id, claim_id=c.id)
        if relationship_type:
            lq = lq.filter(EvidenceLink.relationship_type == relationship_type)
        if origin:
            lq = lq.filter(EvidenceLink.origin == origin)
        if review_status:
            lq = lq.filter(EvidenceLink.review_status == review_status)
        if document_id:
            lq = lq.filter(EvidenceLink.document_id == document_id)
        links = lq.order_by(EvidenceLink.created_at.asc()).all()
        grouped: dict[str, list] = {}
        for lnk in links:
            item = _link_out(lnk, names)
            item["evidence"] = _evidence_snapshot(
                db, item["evidence_kind"], lnk.evidence_ref_id)
            grouped.setdefault(lnk.relationship_type, []).append(item)
        out.append({"claim": _claim_snapshot(db, c.id), "coverage": cov.get(c.id, "no_evidence"),
                    "coverage_label": coverage_label(cov.get(c.id, "no_evidence")),
                    "links": grouped, "link_total": len(links)})
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "claims": out}


@router.get("/cases/{case_id}/evidence/links")
def list_links(case_id: str, version_id: str = "", claim_id: str = "",
               evidence_ref_id: str = "", relationship_type: str = "", origin: str = "",
               review_status: str = "", document_id: str = "",
               min_confidence: float = Query(0.0, ge=0.0, le=1.0),
               page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200),
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if relationship_type and relationship_type not in EVIDENCE_LINK_TYPES:
        raise AppError("validation_error", f"Unknown relationship_type '{relationship_type}'.", 422)
    if origin and origin not in EVIDENCE_ORIGINS:
        raise AppError("validation_error", f"Unknown origin '{origin}'.", 422)
    if review_status and review_status not in GRAPH_REVIEW:
        raise AppError("validation_error", f"Unknown review_status '{review_status}'.", 422)
    _check_id(db, case.id, document_id or None)
    if claim_id and not db.query(ExtractedClaim).filter_by(id=claim_id, case_id=case.id).first():
        raise AppError("validation_error", "Unknown claim_id for this case.", 422)
    v = _resolve_version(db, case.id, version_id or None)
    query = db.query(EvidenceLink).filter_by(version_id=v.id)
    if claim_id:
        query = query.filter(EvidenceLink.claim_id == claim_id)
    if evidence_ref_id:
        query = query.filter(EvidenceLink.evidence_ref_id == evidence_ref_id)
    if relationship_type:
        query = query.filter(EvidenceLink.relationship_type == relationship_type)
    if origin:
        query = query.filter(EvidenceLink.origin == origin)
    if review_status:
        query = query.filter(EvidenceLink.review_status == review_status)
    if document_id:
        query = query.filter(EvidenceLink.document_id == document_id)
    if min_confidence:
        query = query.filter(EvidenceLink.confidence >= min_confidence)
    total = query.count()
    rows = query.order_by(EvidenceLink.created_at.asc()).offset((page - 1) * per_page).limit(per_page).all()
    names = _doc_names(db, case.id)
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "links": [_link_out(r, names) for r in rows]}


@router.get("/cases/{case_id}/evidence/items")
def list_evidence_items(case_id: str, q: str = "", evidence_type: str = "",
                        presence: str = "", document_id: str = "",
                        page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    _check_id(db, case.id, document_id or None)
    run_ids = _latest_run_ids(db, case.id)
    query = db.query(EvidenceReference).filter(EvidenceReference.extraction_run_id.in_(run_ids)) \
        if run_ids else db.query(EvidenceReference).filter_by(case_id="__none__")
    if q:
        query = query.filter((EvidenceReference.description.ilike(f"%{q}%"))
                             | (EvidenceReference.exhibit_ref.ilike(f"%{q}%")))
    if evidence_type:
        query = query.filter(EvidenceReference.evidence_type == evidence_type)
    if presence:
        query = query.filter(EvidenceReference.evidence_presence == presence)
    if document_id:
        query = query.filter(EvidenceReference.document_id == document_id)
    total = query.count()
    rows = query.order_by(EvidenceReference.created_at.asc()).offset((page - 1) * per_page).limit(per_page).all()
    names = _doc_names(db, case.id)
    v = _current(db, case.id)
    link_counts: dict[str, int] = {}
    if v is not None:
        for (eid,) in db.query(EvidenceLink.evidence_ref_id).filter_by(version_id=v.id).all():
            link_counts[eid] = link_counts.get(eid, 0) + 1
    items = []
    for e in rows:
        doc_exists = e.document_id in names
        items.append({"id": e.id, "kind": "evidence", "label": e.exhibit_ref or e.description,
                      "description": e.description, "evidence_type": e.evidence_type,
                      "exhibit_ref": e.exhibit_ref, "related_party": e.related_party,
                      "presence": e.evidence_presence,
                      "availability": "document_in_case_file" if doc_exists else "reference_only",
                      "availability_note": ("Source document is in the case file."
                                            if doc_exists else
                                            "Referenced only — the underlying document is not in the case file."),
                      "document_id": e.document_id, "document_name": names.get(e.document_id or "", ""),
                      "page_number": e.page_number, "quote_text": e.quote_text or e.description,
                      "extraction_run_id": e.extraction_run_id, "confidence": e.confidence,
                      "review_status": e.review_status, "linked_claims": link_counts.get(e.id, 0)})
    return {"total": total, "page": page, "per_page": per_page, "items": items}


@router.get("/cases/{case_id}/evidence/items/{evidence_ref_id}")
def evidence_item_detail(case_id: str, evidence_ref_id: str, version_id: str = "",
                         db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    e = db.query(EvidenceReference).filter_by(id=evidence_ref_id, case_id=case.id).first()
    if not e:
        raise AppError("not_found", "Evidence reference not found.", 404)
    names = _doc_names(db, case.id)
    v = _resolve_version(db, case.id, version_id or None)
    links = db.query(EvidenceLink).filter_by(version_id=v.id, evidence_ref_id=e.id).all()
    linked = []
    for lnk in links:
        item = _link_out(lnk, names)
        item["claim"] = _claim_snapshot(db, lnk.claim_id)
        linked.append(item)
    doc_exists = e.document_id in names
    return {"evidence": {"id": e.id, "kind": "evidence", "label": e.exhibit_ref or e.description,
                         "description": e.description, "evidence_type": e.evidence_type,
                         "exhibit_ref": e.exhibit_ref, "related_party": e.related_party,
                         "presence": e.evidence_presence,
                         "availability": "document_in_case_file" if doc_exists else "reference_only",
                         "document_id": e.document_id,
                         "document_name": names.get(e.document_id or "", ""),
                         "page_number": e.page_number, "quote_text": e.quote_text or e.description,
                         "extraction_run_id": e.extraction_run_id, "confidence": e.confidence,
                         "review_status": e.review_status},
            "links": linked, "version": _version_out(db, v)}


@router.get("/cases/{case_id}/evidence/claims/{claim_id}")
def claim_evidence_detail(case_id: str, claim_id: str, version_id: str = "",
                          db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    claim = _claim_snapshot(db, claim_id)
    if not claim or db.query(ExtractedClaim).filter_by(id=claim_id, case_id=case.id).first() is None:
        raise AppError("not_found", "Claim not found.", 404)
    v = _resolve_version(db, case.id, version_id or None)
    names = _doc_names(db, case.id)
    links = db.query(EvidenceLink).filter_by(version_id=v.id, claim_id=claim_id) \
        .order_by(EvidenceLink.created_at.asc()).all()
    grouped: dict[str, list] = {}
    by_claim = [{"relationship_type": r.relationship_type, "origin": r.origin,
                 "review_status": r.review_status} for r in links]
    for lnk in links:
        item = _link_out(lnk, names)
        item["evidence"] = _evidence_snapshot(db, item["evidence_kind"], lnk.evidence_ref_id)
        grouped.setdefault(lnk.relationship_type, []).append(item)
    ctext = " ".join([claim["title"] or "", claim["description"] or ""])
    contradictions = []
    for cd in db.query(ContradictionCandidate).filter_by(case_id=case.id).all():
        if _overlap(cd.statement_a, ctext) >= 0.4 or _overlap(cd.statement_b, ctext) >= 0.4:
            contradictions.append({"id": cd.id, "statement_a": cd.statement_a,
                                   "document_a_id": cd.document_a_id, "page_a": cd.page_a,
                                   "statement_b": cd.statement_b,
                                   "document_b_id": cd.document_b_id, "page_b": cd.page_b,
                                   "reason": cd.reason, "review_status": cd.review_status})
            if len(contradictions) >= 10:
                break
    cov = coverage_for(by_claim)
    return {"claim": claim, "coverage": cov, "links": grouped,
            "contradictions": contradictions, "version": _version_out(db, v)}


@router.get("/cases/{case_id}/evidence/versions")
def list_evidence_versions(case_id: str, db: DbSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    rows = (db.query(EvidenceMapVersion).filter_by(case_id=case.id)
            .order_by(EvidenceMapVersion.version_number.desc()).limit(50).all())
    return {"versions": [_version_out(db, v) for v in rows], "total": len(rows)}


@router.get("/cases/{case_id}/evidence/versions/{version_id}")
def evidence_version_detail(case_id: str, version_id: str, db: DbSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    return {"version": _version_out(db, _resolve_version(db, case_id, version_id))}


@router.post("/cases/{case_id}/evidence/regenerate", status_code=202)
def regenerate_evidence(case_id: str, body: EvidenceRegenerateIn, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    case = require_case_access(db, case_id, user, edit=True)
    running = db.query(EvidenceMapVersion).filter_by(case_id=case.id, status="GENERATING").first()
    if running:
        return {"version": _version_out(db, running), "queued": True,
                "hint": "Evidence mapping is already generating for this case."}
    queued = False
    try:
        from app.evidence.mapping import broker_up
        if broker_up():
            try:
                from app.worker import celery_app
                res = celery_app.send_task("build_evidence_map", args=[case.id, user.id])
                queued = bool(getattr(res, "id", ""))
                if queued:
                    audit(db, user.id, "evidence.regeneration.requested",
                          org_id=case.organization_id, case_id=case.id,
                          detail={"task_id": getattr(res, "id", "")})
                    db.commit()
                    return {"queued": True, "task_id": getattr(res, "id", ""),
                            "version": None, "hint": "Evidence mapping queued on the worker."}
            except Exception:
                queued = False
    except Exception:
        queued = False
    if not queued:
        from app.evidence.mapping import build_evidence_map
        try:
            out = build_evidence_map(case.id, db, requested_by=user.id, reason=body.reason or "")
        except ValueError as ve:
            raise AppError("conflict", str(ve), 409)
        except Exception as exc:
            raise AppError("internal_error", f"Evidence mapping failed: {type(exc).__name__}", 500)
        v = db.get(EvidenceMapVersion, out["version_id"])
        audit(db, user.id, "evidence.regenerated", org_id=case.organization_id,
              case_id=case.id, detail={"version_id": v.id, "version_number": v.version_number,
                                       "claims": v.claim_count, "links": v.link_count,
                                       "reused": out.get("reused", False)})
        db.commit()
        return {"version": _version_out(db, v), "queued": False, "reused": out.get("reused", False)}


def _apply_review(db, case, user, link: EvidenceLink, body: EvidenceReviewIn):
    before, before_rel = link.review_status, link.relationship_type
    if body.action == "accept":
        link.review_status = "ACCEPTED"
    elif body.action == "reject":
        link.review_status = "REJECTED"
    elif body.action == "needs_clarification":
        link.review_status = "NEEDS_CLARIFICATION"
    else:  # correct
        if not body.relationship_type:
            raise AppError("validation_error", "correct requires a relationship_type.", 422)
        link.review_status = "CORRECTED"
        link.relationship_type = body.relationship_type
    link.reviewed_by = user.id
    link.reviewed_at = datetime.now(UTC)
    link.reviewer_note = body.note[:2000]
    ovr = db.query(EvidenceLinkOverride).filter_by(case_id=case.id, link_key=link.link_key).first()
    if ovr is None:
        ovr = EvidenceLinkOverride(organization_id=case.organization_id, case_id=case.id,
                   link_key=link.link_key, reviewed_by=user.id)
        db.add(ovr)
    ovr.review_status = link.review_status
    ovr.relationship_type = body.relationship_type if body.action == "correct" else ""
    ovr.reviewer_note = body.note[:2000]
    ovr.reviewed_by = user.id
    audit(db, user.id, "evidence.link.reviewed", org_id=case.organization_id,
          case_id=case.id, detail={"version_id": link.version_id, "link_key": link.link_key,
                                   "action": body.action, "before": before,
                                   "before_relationship": before_rel,
                                   "after_relationship": link.relationship_type,
                                   "original_preserved": True})
    db.commit()


@router.patch("/cases/{case_id}/evidence/links/{link_id}")
def review_link(case_id: str, link_id: str, body: EvidenceReviewIn, request: Request,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    lnk = db.query(EvidenceLink).filter_by(id=link_id, case_id=case.id).first()
    if not lnk:
        raise AppError("not_found", "Evidence link not found.", 404)
    _apply_review(db, case, user, lnk, body)
    return {"link": _link_out(db.get(EvidenceLink, lnk.id), _doc_names(db, case.id))}


@router.post("/cases/{case_id}/evidence/links", status_code=201)
def create_manual_link(case_id: str, body: EvidenceManualLinkIn, request: Request,
                       db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    case = require_case_access(db, case_id, user, edit=True)
    claim = db.query(ExtractedClaim).filter_by(id=body.claim_id, case_id=case.id).first()
    if not claim:
        raise AppError("validation_error", "Unknown claim_id for this case.", 422)
    if body.evidence_kind == "financial":
        ev = db.query(FinancialRecord).filter_by(id=body.evidence_ref_id, case_id=case.id).first()
        ev_doc, ev_page, ev_quote = (ev.document_id, ev.page_number, ev.quote_text or ev.amount_text) if ev else (None, None, None)
    else:
        ev = db.query(EvidenceReference).filter_by(id=body.evidence_ref_id, case_id=case.id).first()
        ev_doc, ev_page, ev_quote = (ev.document_id, ev.page_number, ev.quote_text or ev.description) if ev else (None, None, None)
    if not ev:
        raise AppError("validation_error", "Unknown evidence_ref_id for this case.", 422)
    existing = db.query(EvidenceManualLink).filter_by(
        case_id=case.id, claim_id=claim.id, evidence_ref_id=ev.id).first()
    if existing and existing.status == "ACTIVE":
        raise AppError("conflict", "An active manual link already exists for this claim and evidence.", 409)
    if existing:
        existing.status = "ACTIVE"
        existing.relationship_type = body.relationship_type
        existing.reviewer_note = body.note[:2000]
        existing.provenance = {"reactivated": True}
        existing.created_by = user.id
        manual = existing
    else:
        manual = EvidenceManualLink(organization_id=case.organization_id, case_id=case.id,
                                    claim_id=claim.id, evidence_ref_id=ev.id,
                                    relationship_type=body.relationship_type,
                                    reviewer_note=body.note[:2000],
                                    provenance={"evidence_kind": body.evidence_kind,
                                                "document_id": ev_doc, "page_number": ev_page,
                                                "quote": (ev_quote or "")[:500]},
                                    created_by=user.id)
        db.add(manual)
    audit(db, user.id, "evidence.link.manual_added", org_id=case.organization_id,
          case_id=case.id, detail={"claim_id": claim.id, "evidence_ref_id": ev.id,
                                   "relationship_type": body.relationship_type})
    db.commit()
    # Materialize into the CURRENT snapshot immediately so the workspace shows it.
    v = _current(db, case.id)
    if v is None:
        db.refresh(manual)
        return {"manual_link": {"id": manual.id, "status": manual.status},
                "hint": "Saved. Generate the evidence map to materialize it."}
    key = link_key_for(body.relationship_type, claim.id, body.evidence_kind, ev.id)
    row = db.query(EvidenceLink).filter_by(version_id=v.id, link_key=key).first()
    if row is None:
        row = EvidenceLink(version_id=v.id, organization_id=case.organization_id, case_id=case.id,
                           link_key=key, claim_id=claim.id, evidence_ref_id=ev.id,
                           relationship_type=body.relationship_type,
                           direction="EVIDENCE_TO_CLAIM", origin="HUMAN", confidence=1.0,
                           review_status="ACCEPTED", reviewed_by=user.id,
                           reviewed_at=datetime.now(UTC), reviewer_note=body.note[:2000],
                           document_id=ev_doc if ev_doc in _doc_names(db, case.id) else None,
                           page_number=ev_page, quote_text=(ev_quote or "")[:2000],
                           provenance={"evidence_kind": body.evidence_kind,
                                       "manual_link_id": manual.id,
                                       "reason": "Human-identified relationship."})
        db.add(row)
        v.link_count = db.query(EvidenceLink).filter_by(version_id=v.id).count() + 1
        db.commit()
    db.refresh(manual)
    return {"manual_link": {"id": manual.id, "status": manual.status},
            "link": _link_out(db.get(EvidenceLink, row.id), _doc_names(db, case.id))}


@router.delete("/cases/{case_id}/evidence/links/manual/{manual_id}")
def withdraw_manual_link(case_id: str, manual_id: str, request: Request,
                         db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    m = db.query(EvidenceManualLink).filter_by(id=manual_id, case_id=case.id, status="ACTIVE").first()
    if not m:
        raise AppError("not_found", "Manual link not found.", 404)
    m.status = "WITHDRAWN"  # history preserved; next regeneration drops it
    v = _current(db, case.id)
    removed = 0
    if v is not None:
        rows = db.query(EvidenceLink).filter_by(version_id=v.id, claim_id=m.claim_id,
                                                evidence_ref_id=m.evidence_ref_id, origin="HUMAN").all()
        for r in rows:
            db.delete(r)
            removed += 1
        v.link_count = max(0, (v.link_count or 0) - removed)
    audit(db, user.id, "evidence.link.manual_withdrawn", org_id=case.organization_id,
          case_id=case.id, detail={"manual_link_id": m.id, "removed_snapshot_links": removed})
    db.commit()
    return {"status": "withdrawn"}
