"""Phase 6 case timeline API: versioned chronological snapshots, review, date correction."""
import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import (
    DATE_STATUSES,
    GRAPH_REVIEW,
    Document,
    ExtractedClaim,
    EvidenceReference,
    TimelineConflict,
    TimelineEntry,
    TimelineEntryOverride,
    TimelineVersion,
    User,
)
from app.db.session import get_db
from app.evidence.schemas import (
    TimelineDateCorrectIn,
    TimelineRegenerateIn,
    TimelineReviewIn,
)
from app.evidence.timeline import compute_timeline_stale

router = APIRouter(tags=["timeline"])


def _doc_names(db: DbSession, case_id: str) -> dict[str, str]:
    return {d.id: d.original_filename for d in db.query(Document).filter_by(case_id=case_id).all()}


def _version_out(db: DbSession, v: TimelineVersion, stale: bool | None = None) -> dict:
    if stale is None:
        stale = compute_timeline_stale(db, v.case_id, v) if v.status in ("CURRENT", "STALE") else False
    return {"id": v.id, "case_id": v.case_id, "version_number": v.version_number,
            "status": "STALE" if (stale and v.status == "CURRENT") else v.status,
            "stale": bool(stale), "run_ids": v.run_ids or [], "document_ids": v.document_ids or [],
            "event_count": v.event_count, "conflict_count": v.conflict_count,
            "undated_count": v.undated_count, "stats": v.stats or {},
            "error_message": v.error_message,
            "created_at": v.created_at.isoformat() if v.created_at else None,
            "updated_at": v.updated_at.isoformat() if v.updated_at else None}


def _current(db: DbSession, case_id: str) -> TimelineVersion | None:
    return (db.query(TimelineVersion).filter_by(case_id=case_id)
            .filter(TimelineVersion.status.in_(("CURRENT", "STALE")))
            .order_by(TimelineVersion.version_number.desc()).first())


def _resolve_version(db: DbSession, case_id: str, version_id: str | None) -> TimelineVersion:
    if version_id:
        v = db.query(TimelineVersion).filter_by(id=version_id, case_id=case_id).first()
        if not v:
            raise AppError("not_found", "Timeline version not found.", 404)
        return v
    v = _current(db, case_id)
    if not v:
        v = (db.query(TimelineVersion).filter_by(case_id=case_id)
             .order_by(TimelineVersion.version_number.desc()).first())
    if not v:
        raise AppError("not_found", "No timeline for this case yet. Generate the timeline.", 404)
    return v


def _entry_out(en: TimelineEntry, names: dict[str, str]) -> dict:
    return {"id": en.id, "version_id": en.version_id, "entry_key": en.entry_key,
            "event_id": en.event_id, "description": en.description,
            "event_category": en.event_category,
            "date_as_written": en.date_as_written, "normalized_date": en.normalized_date,
            "date_precision": en.date_precision, "date_status": en.date_status,
            "sort_key": en.sort_key, "document_date": en.document_date,
            "document_id": en.document_id,
            "document_name": names.get(en.document_id or "", ""),
            "page_number": en.page_number, "quote_text": en.quote_text,
            "extraction_run_id": en.extraction_run_id, "entities": en.entities or [],
            "related_claim_ids": en.related_claim_ids or [],
            "related_evidence_ids": en.related_evidence_ids or [],
            "origin": en.origin, "confidence": en.confidence,
            "review_status": en.review_status, "reviewed_by": en.reviewed_by,
            "reviewed_at": en.reviewed_at.isoformat() if en.reviewed_at else None,
            "reviewer_note": en.reviewer_note,
            "conflict_group_id": en.conflict_group_id,
            "graph_node_key": en.graph_node_key,
            "provenance": en.provenance or {},
            "created_at": en.created_at.isoformat() if en.created_at else None}


def _conflict_out(cf: TimelineConflict, names: dict[str, str]) -> dict:
    stmts = []
    for s in (cf.statements or []):
        d = dict(s)
        if d.get("document_id"):
            d["document_name"] = names.get(d["document_id"], "")
        stmts.append(d)
    return {"id": cf.id, "version_id": cf.version_id,
            "conflict_group_id": cf.conflict_group_id, "entry_ids": cf.entry_ids or [],
            "reason": cf.reason, "statements": stmts,
            "review_status": cf.review_status, "reviewed_by": cf.reviewed_by,
            "reviewed_at": cf.reviewed_at.isoformat() if cf.reviewed_at else None,
            "reviewer_note": cf.reviewer_note}


def _check_id(db: DbSession, case_id: str, doc_id: str | None):
    if doc_id and not db.query(Document).filter_by(id=doc_id, case_id=case_id).first():
        raise AppError("validation_error", "Unknown document_id for this case.", 422)


@router.get("/cases/{case_id}/timeline/overview")
def timeline_overview(case_id: str, db: DbSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    v = _current(db, case.id)
    versions_total = db.query(TimelineVersion).filter_by(case_id=case.id).count()
    if not v:
        latest_failed = (db.query(TimelineVersion).filter_by(case_id=case.id)
                         .order_by(TimelineVersion.version_number.desc()).first())
        return {"version": _version_out(db, latest_failed) if latest_failed else None,
                "stale": False, "versions_total": versions_total,
                "date_status_counts": {}, "category_counts": {},
                "documents": [{"id": d.id, "name": d.original_filename}
                              for d in db.query(Document).filter_by(case_id=case.id).all()],
                "hint": "No timeline yet. Generate it from extracted events."}
    stale = compute_timeline_stale(db, case.id, v)
    entries = db.query(TimelineEntry).filter_by(version_id=v.id).all()
    status_counts: dict[str, int] = {}
    cat_counts: dict[str, int] = {}
    for en in entries:
        status_counts[en.date_status] = status_counts.get(en.date_status, 0) + 1
        cat_counts[en.event_category] = cat_counts.get(en.event_category, 0) + 1
    return {"version": _version_out(db, v, stale), "stale": stale,
            "versions_total": versions_total,
            "date_status_counts": status_counts, "category_counts": cat_counts,
            "documents": [{"id": d.id, "name": d.original_filename}
                          for d in db.query(Document).filter_by(case_id=case.id).all()],
            "hint": "Occurrence dates come from the documents; document dates are shown separately."}


@router.get("/cases/{case_id}/timeline/events")
def list_events(case_id: str, version_id: str = "", q: str = "", event_category: str = "",
                entity: str = "", document_id: str = "", review_status: str = "",
                date_status: str = "", date_from: str = "", date_to: str = "",
                include_undated: bool = Query(True),
                conflicts_only: bool = Query(False),
                sort: str = Query("asc", pattern="^(asc|desc)$"),
                page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200),
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if review_status and review_status not in GRAPH_REVIEW:
        raise AppError("validation_error", f"Unknown review_status '{review_status}'.", 422)
    if date_status and date_status not in DATE_STATUSES:
        raise AppError("validation_error", f"Unknown date_status '{date_status}'.", 422)
    for bound, name in ((date_from, "date_from"), (date_to, "date_to")):
        if bound and not re.match(r"^\d{4}(-\d{2}(-\d{2})?)?$", bound):
            raise AppError("validation_error", f"{name} must look like YYYY, YYYY-MM or YYYY-MM-DD.", 422)
    _check_id(db, case.id, document_id or None)
    v = _resolve_version(db, case.id, version_id or None)
    query = db.query(TimelineEntry).filter_by(version_id=v.id)
    if q:
        query = query.filter(TimelineEntry.description.ilike(f"%{q}%"))
    if event_category:
        query = query.filter(TimelineEntry.event_category == event_category)
    if document_id:
        query = query.filter(TimelineEntry.document_id == document_id)
    if review_status:
        query = query.filter(TimelineEntry.review_status == review_status)
    if date_status:
        query = query.filter(TimelineEntry.date_status == date_status)
    if conflicts_only:
        query = query.filter(TimelineEntry.conflict_group_id.is_not(None))
    if not include_undated:
        query = query.filter(TimelineEntry.date_status != "UNDATED")
    rows = query.all()
    if entity:
        en = entity.lower()
        rows = [r for r in rows if any(en in (x or "").lower() for x in (r.entities or []))]
    if date_from:
        rows = [r for r in rows if (r.normalized_date or "") >= date_from]
    if date_to:
        # Only dated entries participate in range bounds; undated stay listed
        # unless the caller hides them via include_undated=false.
        rows = [r for r in rows if not r.normalized_date or r.normalized_date <= date_to]
    rows.sort(key=lambda r: (r.sort_key or "~~~~", r.created_at or r.entry_key),
              reverse=(sort == "desc"))
    total = len(rows)
    page_rows = rows[(page - 1) * per_page: page * per_page]
    names = _doc_names(db, case.id)
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "events": [_entry_out(r, names) for r in page_rows]}


@router.get("/cases/{case_id}/timeline/events/{entry_id}")
def event_detail(case_id: str, entry_id: str, db: DbSession = Depends(get_db),
                 user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    en = db.query(TimelineEntry).filter_by(id=entry_id, case_id=case.id).first()
    if not en:
        raise AppError("not_found", "Timeline entry not found.", 404)
    names = _doc_names(db, case.id)
    claims = []
    for cid in (en.related_claim_ids or [])[:10]:
        c = db.query(ExtractedClaim).filter_by(id=cid).first()
        if c is not None:
            claims.append({"id": c.id, "title": c.title, "claim_kind": c.claim_kind,
                           "claimant": c.claimant, "document_id": c.document_id})
    evidences = []
    for eid in (en.related_evidence_ids or [])[:10]:
        e = db.query(EvidenceReference).filter_by(id=eid).first()
        if e is not None:
            evidences.append({"id": e.id, "kind": "evidence",
                              "label": e.exhibit_ref or e.description,
                              "evidence_type": e.evidence_type, "document_id": e.document_id,
                              "page_number": e.page_number})
    conflicts = []
    if en.conflict_group_id:
        for cf in db.query(TimelineConflict).filter_by(
                version_id=en.version_id, conflict_group_id=en.conflict_group_id).all():
            conflicts.append(_conflict_out(cf, names))
    return {"entry": _entry_out(en, names), "related_claims": claims,
            "related_evidence": evidences, "conflicts": conflicts,
            "version": _version_out(db, db.get(TimelineVersion, en.version_id))}


@router.get("/cases/{case_id}/timeline/conflicts")
def list_conflicts(case_id: str, version_id: str = "",
                   page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    v = _resolve_version(db, case.id, version_id or None)
    query = db.query(TimelineConflict).filter_by(version_id=v.id) \
        .order_by(TimelineConflict.created_at.asc())
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    names = _doc_names(db, case.id)
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "conflicts": [_conflict_out(r, names) for r in rows]}


@router.get("/cases/{case_id}/timeline/versions")
def list_timeline_versions(case_id: str, db: DbSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    rows = (db.query(TimelineVersion).filter_by(case_id=case.id)
            .order_by(TimelineVersion.version_number.desc()).limit(50).all())
    return {"versions": [_version_out(db, v) for v in rows], "total": len(rows)}


@router.get("/cases/{case_id}/timeline/versions/{version_id}")
def timeline_version_detail(case_id: str, version_id: str, db: DbSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    return {"version": _version_out(db, _resolve_version(db, case_id, version_id))}


@router.post("/cases/{case_id}/timeline/regenerate", status_code=202)
def regenerate_timeline(case_id: str, body: TimelineRegenerateIn, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    case = require_case_access(db, case_id, user, edit=True)
    running = db.query(TimelineVersion).filter_by(case_id=case.id, status="GENERATING").first()
    if running:
        return {"version": _version_out(db, running), "queued": True,
                "hint": "Timeline generation is already running for this case."}
    reason = body.reason or ""
    queued = False
    try:
        from app.evidence.mapping import broker_up
        if broker_up():
            try:
                from app.worker import celery_app
                res = celery_app.send_task("build_timeline", args=[case.id, user.id])
                queued = bool(getattr(res, "id", ""))
                if queued:
                    audit(db, user.id, "timeline.regeneration.requested",
                          org_id=case.organization_id, case_id=case.id,
                          detail={"task_id": getattr(res, "id", "")})
                    db.commit()
                    return {"queued": True, "task_id": getattr(res, "id", ""),
                            "version": None, "hint": "Timeline generation queued on the worker."}
            except Exception:
                queued = False
    except Exception:
        queued = False
    if not queued:
        from app.evidence.timeline import build_timeline
        try:
            out = build_timeline(case.id, db, requested_by=user.id, reason=reason)
        except ValueError as ve:
            raise AppError("conflict", str(ve), 409)
        except Exception as exc:
            raise AppError("internal_error", f"Timeline generation failed: {type(exc).__name__}", 500)
        v = db.get(TimelineVersion, out["version_id"])
        audit(db, user.id, "timeline.regenerated", org_id=case.organization_id,
              case_id=case.id, detail={"version_id": v.id, "version_number": v.version_number,
                                       "events": v.event_count, "conflicts": v.conflict_count,
                                       "reused": out.get("reused", False)})
        db.commit()
        return {"version": _version_out(db, v), "queued": False, "reused": out.get("reused", False)}


def _apply_review(db, case, user, en: TimelineEntry, action: str, note: str):
    before = en.review_status
    if action == "accept":
        en.review_status = "ACCEPTED"
    elif action == "reject":
        en.review_status = "REJECTED"
    elif action == "needs_clarification":
        en.review_status = "NEEDS_CLARIFICATION"
    else:  # correct: date changes go through the date endpoint so both are validated
        raise AppError("validation_error",
                       "Use the date endpoint for corrections with date_as_written and normalized_date.", 422)
    en.reviewed_by = user.id
    en.reviewed_at = datetime.now(UTC)
    en.reviewer_note = note[:2000]
    ovr = db.query(TimelineEntryOverride).filter_by(case_id=case.id, entry_key=en.entry_key).first()
    if ovr is None:
        ovr = TimelineEntryOverride(organization_id=case.organization_id, case_id=case.id,
                                    entry_key=en.entry_key, reviewed_by=user.id)
        db.add(ovr)
    ovr.review_status = en.review_status
    ovr.reviewer_note = note[:2000]
    ovr.reviewed_by = user.id
    audit(db, user.id, "timeline.entry.reviewed", org_id=case.organization_id,
          case_id=case.id, detail={"version_id": en.version_id, "entry_key": en.entry_key,
                                   "action": action, "before": before,
                                   "original_preserved": True})
    db.commit()


@router.patch("/cases/{case_id}/timeline/events/{entry_id}")
def review_event(case_id: str, entry_id: str, body: TimelineReviewIn, request: Request,
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    en = db.query(TimelineEntry).filter_by(id=entry_id, case_id=case.id).first()
    if not en:
        raise AppError("not_found", "Timeline entry not found.", 404)
    _apply_review(db, case, user, en, body.action, body.note)
    return {"entry": _entry_out(db.get(TimelineEntry, en.id), _doc_names(db, case.id))}


@router.patch("/cases/{case_id}/timeline/events/{entry_id}/date")
def correct_event_date(case_id: str, entry_id: str, body: TimelineDateCorrectIn, request: Request,
                       db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.evidence.schemas import date_status_for as _dsf, sort_key_for as _skf
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    en = db.query(TimelineEntry).filter_by(id=entry_id, case_id=case.id).first()
    if not en:
        raise AppError("not_found", "Timeline entry not found.", 404)
    before = {"date_as_written": en.date_as_written, "normalized_date": en.normalized_date,
              "date_precision": en.date_precision}
    en.date_as_written = body.date_as_written[:200]
    en.normalized_date = body.normalized_date
    en.date_precision = body.date_precision
    en.date_status = _dsf(body.date_precision, body.normalized_date, body.date_as_written)
    en.sort_key = _skf(body.normalized_date)
    en.review_status = "CORRECTED"
    en.reviewed_by = user.id
    en.reviewed_at = datetime.now(UTC)
    en.reviewer_note = (f"[date correction] {body.note[:1500]}".strip() or "Human date correction.")[:2000]
    en.provenance = {**(en.provenance or {}), "occurrence_source": "human correction"}
    ovr = db.query(TimelineEntryOverride).filter_by(case_id=case.id, entry_key=en.entry_key).first()
    if ovr is None:
        ovr = TimelineEntryOverride(organization_id=case.organization_id, case_id=case.id,
                                    entry_key=en.entry_key, reviewed_by=user.id)
        db.add(ovr)
    ovr.review_status = "CORRECTED"
    ovr.corrected_date_as_written = body.date_as_written[:200]
    ovr.corrected_normalized_date = body.normalized_date
    ovr.corrected_precision = body.date_precision
    ovr.reviewer_note = en.reviewer_note
    ovr.reviewed_by = user.id
    audit(db, user.id, "timeline.entry.date_corrected", org_id=case.organization_id,
          case_id=case.id, detail={"version_id": en.version_id, "entry_key": en.entry_key,
                                   "before": before,
                                   "after": {"date_as_written": en.date_as_written,
                                             "normalized_date": en.normalized_date,
                                             "date_precision": en.date_precision},
                                   "original_preserved": True})
    db.commit()
    return {"entry": _entry_out(db.get(TimelineEntry, en.id), _doc_names(db, case.id))}


@router.patch("/cases/{case_id}/timeline/conflicts/{conflict_id}")
def review_conflict(case_id: str, conflict_id: str, body: TimelineReviewIn, request: Request,
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    cf = db.query(TimelineConflict).filter_by(id=conflict_id, case_id=case.id).first()
    if not cf:
        raise AppError("not_found", "Timeline conflict not found.", 404)
    before = cf.review_status
    if body.action == "accept":
        cf.review_status = "ACCEPTED"
    elif body.action == "reject":
        cf.review_status = "REJECTED"
    elif body.action == "needs_clarification":
        cf.review_status = "NEEDS_CLARIFICATION"
    else:
        cf.review_status = "CORRECTED"
    cf.reviewed_by = user.id
    cf.reviewed_at = datetime.now(UTC)
    cf.reviewer_note = body.note[:2000]
    audit(db, user.id, "timeline.conflict.reviewed", org_id=case.organization_id,
          case_id=case.id, detail={"version_id": cf.version_id,
                                   "conflict_group_id": cf.conflict_group_id,
                                   "action": body.action, "before": before})
    db.commit()
    return {"conflict": _conflict_out(db.get(TimelineConflict, cf.id), _doc_names(db, case.id))}
