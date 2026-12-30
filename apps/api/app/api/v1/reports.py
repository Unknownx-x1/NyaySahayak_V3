"""Phase 10: unified case workspace overview + case preparation reports API."""
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, rate_limit, get_current_user, require_case_access
from app.core.errors import AppError
from app.db.models import (ArenaSimulation, AuditLog, CaseReport,
                           CitationCheck, Document, EvidenceLink,
                           EvidenceMapVersion, ExtractedClaim, ExtractedFact,
                           GraphEdge, GraphNode, GraphVersion,
                           LegalResearchReport, ReportVersion, TimelineConflict,
                           TimelineEntry, TimelineVersion, User)
from app.db.session import get_db
from app.reports.types import (DISCLAIMER, REPORT_TYPES, SECTION_LABELS,
                               normalize_config)

router = APIRouter(tags=["reports"])

READ_ROLES_NOTE = "Viewers may read reports and overviews; only editors may create or generate."


# ------------------------------------------------------------- overview ---
def _counts(db, case_id: str) -> dict:
    docs = db.query(Document).filter_by(case_id=case_id).all()
    done_docs = sum(1 for d in docs if d.processing_status in ("COMPLETED", "PARTIALLY_COMPLETED"))
    facts = db.query(ExtractedFact).filter_by(case_id=case_id).count()
    claims = db.query(ExtractedClaim).filter_by(case_id=case_id).all()
    accepted_claims = sum(1 for c in claims if c.review_status in ("ACCEPTED", "CORRECTED"))
    mv = (db.query(EvidenceMapVersion).filter_by(case_id=case_id)
          .filter(EvidenceMapVersion.status.in_(("CURRENT", "STALE")))
          .order_by(EvidenceMapVersion.version_number.desc()).first())
    links = db.query(EvidenceLink).filter_by(version_id=mv.id).all() if mv else []
    accepted_links = sum(1 for ln in links if ln.review_status in ("ACCEPTED", "CORRECTED"))
    tv = (db.query(TimelineVersion).filter_by(case_id=case_id)
          .filter(TimelineVersion.status.in_(("CURRENT", "STALE")))
          .order_by(TimelineVersion.version_number.desc()).first())
    events = db.query(TimelineEntry).filter_by(version_id=tv.id).count() if tv else 0
    conflicts = db.query(TimelineConflict).filter_by(version_id=tv.id).count() if tv else 0
    gv = (db.query(GraphVersion).filter_by(case_id=case_id)
          .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
          .order_by(GraphVersion.version_number.desc()).first())
    nodes = db.query(GraphNode).filter_by(version_id=gv.id).count() if gv else 0
    edges = db.query(GraphEdge).filter_by(version_id=gv.id).count() if gv else 0
    reps = db.query(LegalResearchReport).filter_by(case_id=case_id).count()
    from app.db.models import CaseSavedAuthority
    saved = db.query(CaseSavedAuthority).filter_by(case_id=case_id).count()
    checks = db.query(CitationCheck).filter_by(case_id=case_id).all()
    open_checks = sum(1 for c in checks if c.overall_status not in ("VERIFIED",))
    sims = db.query(ArenaSimulation).filter_by(case_id=case_id).count()
    reports = db.query(CaseReport).filter_by(case_id=case_id).count()
    return {
        "documents": len(docs), "documents_processed": done_docs,
        "facts": facts, "claims": len(claims), "claims_reviewed": accepted_claims,
        "evidence_links": len(links), "evidence_links_reviewed": accepted_links,
        "evidence_map": mv.status if mv else "missing",
        "timeline_events": events, "timeline_conflicts": conflicts,
        "timeline": tv.status if tv else "missing",
        "graph_nodes": nodes, "graph_edges": edges,
        "graph": gv.status if gv else "missing",
        "research_reports": reps, "saved_authorities": saved,
        "citation_checks": len(checks), "citations_open": open_checks,
        "simulations": sims, "reports": reports,
    }


def _checklist(counts: dict) -> list[dict]:
    items = [
        ("documents", "Upload case documents", counts["documents"] > 0, "/documents"),
        ("processing", "Process documents", counts["documents_processed"] >= counts["documents"] > 0, "/documents"),
        ("intelligence", "Extract intelligence (facts, claims)", counts["facts"] + counts["claims"] > 0, "/intelligence"),
        ("review", "Review extracted intelligence", counts["claims_reviewed"] > 0, "/intelligence"),
        ("evidence", "Generate evidence map", counts["evidence_map"] not in ("missing",), "/evidence"),
        ("timeline", "Generate timeline", counts["timeline"] not in ("missing",), "/timeline"),
        ("research", "Research legal authorities", counts["research_reports"] + counts["saved_authorities"] > 0, "/research"),
        ("citations", "Verify citations", counts["citation_checks"] > 0 and counts["citations_open"] == 0, "/citations"),
        ("arena", "Run courtroom simulation", counts["simulations"] > 0, "/arena"),
        ("report", "Generate preparation report", counts["reports"] > 0, "/reports"),
    ]
    return [{"key": k, "label": label, "done": bool(done), "href": href} for k, label, done, href in items]


@router.get("/cases/{case_id}/workspace/overview")
def workspace_overview(case_id: str, db: DbSession = Depends(get_db),
                       user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    counts = _counts(db, case.id)
    rows = (db.query(AuditLog).filter_by(case_id=case.id)
            .order_by(AuditLog.created_at.desc()).limit(30).all())
    return {
        "case": {"id": case.id, "title": case.title, "case_number": case.case_number,
                 "case_type": case.case_type, "status": case.status,
                 "description": case.description or "",
                 "jurisdiction": case.jurisdiction, "court": case.court,
                 "created_at": case.created_at.isoformat() if case.created_at else None,
                 "updated_at": case.updated_at.isoformat() if case.updated_at else None},
        "counts": counts,
        "preparation": _checklist(counts),
        "activity": [{"id": r.id, "action": r.action,
                      "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows],
        "disclaimer": DISCLAIMER,
    }


# -------------------------------------------------------------- threads ---
def _thread_out(t: CaseReport) -> dict:
    return {"id": t.id, "organization_id": t.organization_id, "case_id": t.case_id,
            "report_type": t.report_type, "title": t.title, "status": t.status,
            "latest_version_number": t.latest_version_number, "stale": t.stale,
            "error_message": t.error_message,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def _version_out(v: ReportVersion) -> dict:
    return {"id": v.id, "report_id": v.report_id, "version_number": v.version_number,
            "status": v.status, "config": v.config, "config_hash": v.config_hash,
            "source_fingerprint": v.source_fingerprint,
            "section_order": v.section_order,
            "pdf_sha256": v.pdf_sha256, "docx_sha256": v.docx_sha256,
            "pdf_pages": v.pdf_pages,
            "has_pdf": bool(v.pdf_key), "has_docx": bool(v.docx_key),
            "error_message": v.error_message,
            "created_at": v.created_at.isoformat() if v.created_at else None}


def _get_thread(db, case_id: str, report_id: str, user: User, edit: bool = False) -> CaseReport:
    case = require_case_access(db, case_id, user, edit=edit)
    t = db.query(CaseReport).filter_by(id=report_id, case_id=case.id).first()
    if not t:
        raise AppError("not_found", "Report not found in this case.", 404)
    return t


def _validate_selection(db, case_id: str, config: dict) -> None:
    """Every explicitly selected id must belong to this case. The snapshot
    assembler filters by case anyway; this turns cross-case refs into a
    loud 422 instead of a silent omission."""
    from app.db.models import (ArenaSimulation, CaseSavedAuthority, CitationCheck,
                               Document, ExtractedClaim, LegalResearchReport)
    pairs = [("document_ids", Document), ("claim_ids", ExtractedClaim),
             ("research_report_ids", LegalResearchReport),
             ("citation_check_ids", CitationCheck),
             ("simulation_ids", ArenaSimulation)]
    invalid: dict[str, list] = {}
    for key, model in pairs:
        ids = list(dict.fromkeys(config.get(key) or []))
        if not ids:
            continue
        mine = {r.id for r in db.query(model).filter(model.id.in_(ids)).all()
                if getattr(r, "case_id", None) == case_id}
        missing = [i for i in ids if i not in mine]
        if missing:
            invalid[key] = missing
    # authority selection travels via research reports / saved authorities;
    # saved-authority ids are validated on the save path already.
    _ = CaseSavedAuthority
    if invalid:
        raise AppError("validation_error", f"References outside this case: {invalid}.", 422)


@router.post("/cases/{case_id}/reports", status_code=201)
def create_report(case_id: str, body: dict, request: Request,
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.reports.pipeline import create_thread
    csrf_check(request)
    rate_limit(request, limit=15)
    case = require_case_access(db, case_id, user, edit=True)
    report_type = (body.get("report_type") or "full_preparation").strip()
    if report_type not in REPORT_TYPES:
        raise AppError("validation_error", f"Unknown report type '{report_type}'.", 422)
    thread = create_thread(db, org_id=case.organization_id, user_id=user.id,
                           case_id=case.id, report_type=report_type,
                           title=body.get("title") or "")
    audit(db, user.id, "report.created", org_id=case.organization_id,
          case_id=case.id, detail={"report_id": thread.id, "report_type": report_type})
    db.commit()
    return {"report": _thread_out(thread), "sections": list(SECTION_LABELS),
            "disclaimer": DISCLAIMER}


@router.get("/cases/{case_id}/reports")
def list_reports(case_id: str, db: DbSession = Depends(get_db),
                 user: User = Depends(get_current_user)):
    from app.reports.pipeline import refresh_stale
    case = require_case_access(db, case_id, user)
    threads = (db.query(CaseReport).filter_by(case_id=case.id)
               .order_by(CaseReport.updated_at.desc()).all())
    for t in threads:
        if t.latest_version_number:
            refresh_stale(db, t.id)
    db.commit()
    return {"total": len(threads), "reports": [_thread_out(t) for t in threads],
            "disclaimer": DISCLAIMER}


@router.get("/cases/{case_id}/reports/{report_id}")
def get_report_thread(case_id: str, report_id: str, db: DbSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    from app.reports.pipeline import refresh_stale
    t = _get_thread(db, case_id, report_id, user)
    if t.latest_version_number:
        refresh_stale(db, t.id)
    versions = (db.query(ReportVersion).filter_by(report_id=t.id)
                .order_by(ReportVersion.version_number.desc()).all())
    return {"report": _thread_out(t),
            "versions": [_version_out(v) for v in versions],
            "disclaimer": DISCLAIMER}


@router.post("/cases/{case_id}/reports/{report_id}/preview")
def preview_report(case_id: str, report_id: str, body: dict, request: Request,
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.reports.assemble import build_snapshot, preview_outline
    csrf_check(request)
    t = _get_thread(db, case_id, report_id, user)
    cfg_in = body.get("config")
    if cfg_in is None:
        latest = (db.query(ReportVersion).filter_by(report_id=t.id)
                  .order_by(ReportVersion.version_number.desc()).first())
        if latest is None or not latest.config:
            raise AppError("validation_error", "config is required: no previous version to preview.", 422)
        cfg_in = latest.config
    try:
        cfg = normalize_config(cfg_in, t.report_type)
    except ValueError as e:
        raise AppError("validation_error", str(e), 422) from e
    _validate_selection(db, t.case_id, cfg)
    snapshot = build_snapshot(db, t.case_id, cfg)
    return {"outline": preview_outline(cfg, snapshot),
            "snapshot_warnings": list(snapshot.get("warnings", [])),
            "disclaimer": DISCLAIMER}


@router.post("/cases/{case_id}/reports/{report_id}/generate", status_code=202)
def generate_report(case_id: str, report_id: str, body: dict, request: Request,
                    db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.reports.pipeline import start_generation
    t = _get_thread(db, case_id, report_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=10)
    cfg_in = body.get("config")
    if cfg_in is None:
        latest = (db.query(ReportVersion).filter_by(report_id=t.id)
                  .order_by(ReportVersion.version_number.desc()).first())
        if latest is None or not latest.config:
            raise AppError("validation_error", "config is required: no previous version to regenerate.", 422)
        cfg_in = latest.config
    try:
        cfg = normalize_config(cfg_in, t.report_type)
    except ValueError as e:
        raise AppError("validation_error", str(e), 422) from e
    _validate_selection(db, t.case_id, cfg)
    try:
        res = start_generation(db, t.id, cfg, user.id)
    except ValueError as e:
        raise AppError("validation_error", str(e), 422)
    audit(db, user.id, "report.generation_requested", org_id=t.organization_id,
          case_id=t.case_id, detail={"report_id": t.id, **{k: v for k, v in res.items() if k != "queued"}})
    db.commit()
    t2 = db.get(CaseReport, t.id)
    state = "queued" if res.get("queued") else res.get("status", t2.status.lower())
    return {"report": _thread_out(t2), "state": state,
            "version_number": res.get("version_number", 0),
            "error": res.get("error", "") or t2.error_message,
            "disclaimer": DISCLAIMER}


@router.get("/cases/{case_id}/reports/{report_id}/versions/{version_number}")
def get_version(case_id: str, report_id: str, version_number: int,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    t = _get_thread(db, case_id, report_id, user)
    v = (db.query(ReportVersion).filter_by(report_id=t.id, version_number=version_number).first())
    if not v:
        raise AppError("not_found", "Report version not found.", 404)
    out = _version_out(v)
    out["warnings"] = list((v.snapshot or {}).get("warnings", []))
    out["excluded_unreviewed"] = bool((v.snapshot or {}).get("excluded_unreviewed", False))
    return {"report": _thread_out(t), "version": out, "disclaimer": DISCLAIMER}


@router.get("/cases/{case_id}/reports/{report_id}/download")
def download_version(case_id: str, report_id: str, format: str = "pdf",
                     version: int = Query(0, ge=0),
                     db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.storage import get_storage
    t = _get_thread(db, case_id, report_id, user)
    if format not in ("pdf", "docx"):
        raise AppError("validation_error", "format must be pdf or docx.", 422)
    q = db.query(ReportVersion).filter_by(report_id=t.id, status="COMPLETED")
    v = q.filter_by(version_number=version).first() if version else q.order_by(
        ReportVersion.version_number.desc()).first()
    if not v:
        raise AppError("not_found", "No completed version to download yet.", 404)
    key = v.pdf_key if format == "pdf" else v.docx_key
    if not key:
        raise AppError("not_found", "Artifact missing for this version.", 404)
    try:
        data = get_storage().get(key)
    except Exception:
        raise AppError("not_found", "Artifact missing from storage.", 404)
    # Integrity: the bytes served must match the hash recorded at generation.
    digest = __import__("hashlib").sha256(data).hexdigest()
    expected = v.pdf_sha256 if format == "pdf" else v.docx_sha256
    if digest != expected:
        raise AppError("conflict", "Stored artifact failed integrity check; refusing to serve it.", 409)
    audit(db, user.id, "report.downloaded", org_id=t.organization_id,
          case_id=t.case_id, detail={"report_id": t.id, "version": v.version_number, "format": format})
    db.commit()
    media = ("application/pdf" if format == "pdf"
             else "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    fname = f"case-report-v{v.version_number}.{format}"
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{fname}"',
                             "Cache-Control": "private, no-store"})


@router.post("/cases/{case_id}/reports/{report_id}/cancel")
def cancel_report(case_id: str, report_id: str, body: dict, request: Request,
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    t = _get_thread(db, case_id, report_id, user, edit=True)
    csrf_check(request)
    _ = body
    if t.status not in ("QUEUED", "GENERATING"):
        raise AppError("validation_error", f"Nothing cancellable (status {t.status}).", 422)
    t.status = "CANCELLED"
    for v in db.query(ReportVersion).filter_by(report_id=t.id, status="GENERATING").all():
        v.status = "CANCELLED"
    audit(db, user.id, "report.cancelled", org_id=t.organization_id,
          case_id=t.case_id, detail={"report_id": t.id})
    db.commit()
    return {"report": _thread_out(t)}
