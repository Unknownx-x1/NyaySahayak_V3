from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import (
    ContradictionCandidate,
    Document,
    DocumentClassification,
    EntityMention,
    EvidenceReference,
    ExtractedClaim,
    ExtractedEntity,
    ExtractedEvent,
    ExtractedFact,
    ExtractionRun,
    FinancialRecord,
    LegalReference,
    User,
)
from app.db.session import get_db
from app.intel.orchestrate import queue_extraction
from app.intel.schemas import REVIEWABLE_FIELDS, ReviewIn

router = APIRouter(tags=["intelligence"])

KINDS = {
    "classifications": DocumentClassification,
    "entities": ExtractedEntity,
    "facts": ExtractedFact,
    "claims": ExtractedClaim,
    "events": ExtractedEvent,
    "legal-references": LegalReference,
    "evidence": EvidenceReference,
    "financials": FinancialRecord,
    "contradictions": ContradictionCandidate,
}
KIND_SEARCH_COLS = {
    "classifications": ("predicted_type", "rationale"), "entities": ("name_as_written", "normalized_name"),
    "facts": ("statement_text",), "claims": ("title", "description"), "events": ("description", "date_as_written"),
    "legal-references": ("act_name", "provision", "citation_string", "case_name"), "evidence": ("description", "exhibit_ref"),
    "financials": ("amount_text", "payer", "payee"), "contradictions": ("reason", "statement_a"),
}


def _base(row):
    return {"id": row.id, "document_id": row.document_id, "page_number": row.page_number,
            "quote_text": row.quote_text, "extraction_method": row.extraction_method, "confidence": row.confidence,
            "review_status": row.review_status, "reviewed_by": row.reviewed_by, "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            "reviewer_note": row.reviewer_note, "corrected_field": row.corrected_field, "corrected_text": row.corrected_text,
            "extraction_run_id": row.extraction_run_id, "created_at": row.created_at.isoformat() if row.created_at else None}


def _serialize(kind: str, row, db: DbSession) -> dict:
    d = _base(row)
    if kind == "classifications":
        d.update({"predicted_type": row.predicted_type, "user_category": row.user_category, "rationale": row.rationale})
    elif kind == "entities":
        mentions = db.query(EntityMention).filter_by(entity_id=row.id).order_by(EntityMention.page_number).limit(20).all()
        d.update({"name_as_written": row.name_as_written, "normalized_name": row.normalized_name,
                  "category": row.category, "roles": row.roles, "aliases": row.aliases,
                  "mentions": [{"page_number": m.page_number, "quote_text": m.quote_text} for m in mentions]})
    elif kind == "facts":
        d.update({"statement_text": row.statement_text, "normalized_text": row.normalized_text,
                  "fact_category": row.fact_category, "epistemic": row.epistemic, "attributed_to": row.attributed_to,
                  "entities": row.entities})
    elif kind == "claims":
        d.update({"title": row.title, "description": row.description, "claimant": row.claimant,
                  "opposing_party": row.opposing_party, "claim_kind": row.claim_kind,
                  "relief_requested": row.relief_requested, "supporting_quotes": row.supporting_quotes})
    elif kind == "events":
        d.update({"description": row.description, "event_category": row.event_category,
                  "date_as_written": row.date_as_written, "normalized_date": row.normalized_date,
                  "date_precision": row.date_precision, "entities": row.entities})
    elif kind == "legal-references":
        d.update({"act_name": row.act_name, "provision": row.provision, "subsection": row.subsection,
                  "article_rule": row.article_rule, "court_name": row.court_name, "case_name": row.case_name,
                  "citation_string": row.citation_string, "exact_text": row.exact_text})
    elif kind == "evidence":
        d.update({"description": row.description, "evidence_type": row.evidence_type, "exhibit_ref": row.exhibit_ref,
                  "related_party": row.related_party, "evidence_presence": row.evidence_presence})
    elif kind == "financials":
        d.update({"amount_text": row.amount_text, "currency": row.currency, "amount_value": row.amount_value,
                  "fin_category": row.fin_category, "payer": row.payer, "payee": row.payee,
                  "date_text": row.date_text, "payment_status": row.payment_status})
    elif kind == "contradictions":
        d.update({"statement_a": row.statement_a, "document_a_id": row.document_a_id, "page_a": row.page_a,
                  "statement_b": row.statement_b, "document_b_id": row.document_b_id, "page_b": row.page_b,
                  "reason": row.reason})
    return d


def _latest_run_ids(db: DbSession, case_id: str) -> list[str]:
    runs = db.query(ExtractionRun).filter_by(case_id=case_id).order_by(ExtractionRun.created_at.desc()).all()
    seen_docs: set[str] = set()
    ids = []
    for r in runs:
        if r.document_id not in seen_docs and r.status in ("COMPLETED", "PARTIAL"):
            seen_docs.add(r.document_id)
            ids.append(r.id)
    return ids


@router.post("/documents/{document_id}/extract", status_code=201)
def start_extract(document_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    doc = db.get(Document, document_id)
    if not doc:
        raise AppError("not_found", "Document not found.", 404)
    require_case_access(db, doc.case_id, user, edit=True)
    if doc.processing_status not in ("COMPLETED", "PARTIALLY_COMPLETED"):
        raise AppError("conflict", "Process the document text before extracting intelligence.", 409)
    run = queue_extraction(doc, db, requested_by=user.id)
    return {"run": {"id": run.id, "status": run.status, "engine": run.engine}}


@router.get("/documents/{document_id}/extraction")
def doc_extraction(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.get(Document, document_id)
    if not doc:
        raise AppError("not_found", "Document not found.", 404)
    require_case_access(db, doc.case_id, user)
    run = db.query(ExtractionRun).filter_by(document_id=doc.id).order_by(ExtractionRun.created_at.desc()).first()
    if not run:
        return {"run": None}
    counts = {}
    for slug, model in KINDS.items():
        counts[slug] = db.query(model).filter_by(extraction_run_id=run.id).count()
    return {"run": {"id": run.id, "status": run.status, "engine": run.engine, "stats": run.stats,
                    "error_message": run.error_message,
                    "created_at": run.created_at.isoformat() if run.created_at else None,
                    "completed_at": run.completed_at.isoformat() if run.completed_at else None},
            "counts": counts}


@router.get("/cases/{case_id}/intelligence")
def case_summary(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    docs = db.query(Document).filter_by(case_id=case.id).all()
    run_ids = _latest_run_ids(db, case.id)
    totals: dict[str, int] = {k: 0 for k in KINDS}
    pending = 0
    per_doc = []
    for d in docs:
        run = db.query(ExtractionRun).filter(ExtractionRun.document_id == d.id,
                                             ExtractionRun.status.in_(("COMPLETED", "PARTIAL", "RUNNING", "QUEUED", "FAILED"))).order_by(ExtractionRun.created_at.desc()).first()
        counts = {}
        if run and run.status in ("COMPLETED", "PARTIAL"):
            for slug, model in KINDS.items():
                c = db.query(model).filter_by(extraction_run_id=run.id).count()
                counts[slug] = c
                totals[slug] += c
            pending += db.query(ExtractedFact).filter(ExtractedFact.extraction_run_id == run.id, ExtractedFact.review_status.in_(("PENDING_REVIEW", "NEEDS_CLARIFICATION"))).count()
            for model in (ExtractedEntity, ExtractedClaim, ExtractedEvent, LegalReference, EvidenceReference,
                          FinancialRecord, ContradictionCandidate, DocumentClassification):
                pending += db.query(model).filter(model.extraction_run_id == run.id, model.review_status.in_(("PENDING_REVIEW", "NEEDS_CLARIFICATION"))).count()
        per_doc.append({"document_id": d.id, "filename": d.original_filename,
                        "run": {"id": run.id, "status": run.status, "engine": run.engine} if run else None,
                        "counts": counts})
    runs_total = db.query(ExtractionRun).filter_by(case_id=case.id).count()
    return {"documents_total": len(docs), "documents_extracted": len(run_ids), "runs_total": runs_total,
            "totals": totals, "pending_reviews": pending, "per_document": per_doc}


@router.get("/cases/{case_id}/intelligence/{kind}")
def list_kind(case_id: str, kind: str, q: str = "", review_status: str = "", epistemic: str = "",
              page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
              db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    model = KINDS.get(kind)
    if not model:
        raise AppError("not_found", f"Unknown intelligence kind '{kind}'.", 404)
    run_ids = _latest_run_ids(db, case_id)
    if not run_ids:
        return {"kind": kind, "total": 0, "page": page, "per_page": per_page, "items": []}
    # Only items from the latest completed run per document are listed, so re-extraction
    # supersedes older output instead of duplicating it (review history stays in the audit log).
    query = db.query(model).filter(model.case_id == case_id, model.extraction_run_id.in_(run_ids))
    if q:
        cols = KIND_SEARCH_COLS[kind]
        query = query.filter(or_(*[getattr(model, c).ilike(f"%{q}%") for c in cols]))
    if review_status:
        query = query.filter(model.review_status == review_status)
    if epistemic:
        if kind != "facts":
            raise AppError("validation_error", "epistemic filter applies to facts only.", 422)
        query = query.filter(model.epistemic == epistemic)
    total = query.count()
    rows = query.order_by(model.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return {"kind": kind, "total": total, "page": page, "per_page": per_page,
            "items": [_serialize(kind, r, db) for r in rows]}


@router.patch("/cases/{case_id}/intelligence/{kind}/{item_id}")
def review_item(case_id: str, kind: str, item_id: str, body: ReviewIn, request: Request,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    require_case_access(db, case_id, user, edit=True)
    model = KINDS.get(kind)
    if not model:
        raise AppError("not_found", f"Unknown intelligence kind '{kind}'.", 404)
    row = db.query(model).filter_by(id=item_id, case_id=case_id).first()
    if not row:
        raise AppError("not_found", "Item not found.", 404)
    before = row.review_status
    if body.action == "accept":
        row.review_status = "ACCEPTED"
    elif body.action == "reject":
        row.review_status = "REJECTED"
    else:  # correct
        # Route slugs are hyphenated ("legal-references"); the reviewable-field
        # registry is keyed with underscores. Normalize so corrections work.
        allowed = REVIEWABLE_FIELDS.get(kind.replace("-", "_"), set())
        if not body.corrected_field or body.corrected_field not in allowed or not body.corrected_text.strip():
            raise AppError("validation_error", f"correct requires corrected_field in {sorted(allowed)} and non-empty corrected_text.", 422)
        row.review_status = "CORRECTED"
        row.corrected_field = body.corrected_field
        row.corrected_text = body.corrected_text.strip()[:4000]
    row.reviewed_by = user.id
    row.reviewed_at = datetime.now(UTC)
    row.reviewer_note = body.note[:2000]
    audit(db, user.id, "intelligence.reviewed", org_id=row.organization_id, case_id=case_id,
          detail={"kind": kind, "item_id": row.id, "action": body.action, "before": before, "original_preserved": True})
    try:
        from app.graph.build import mark_stale as _mark_graph_stale
        _mark_graph_stale(db, case_id)
        if kind in ("claims", "evidence", "financials", "facts", "contradictions"):
            from app.evidence.mapping import mark_evidence_stale as _mark_evidence_stale
            _mark_evidence_stale(db, case_id)
        if kind in ("events", "facts", "claims", "evidence", "financials"):
            from app.evidence.timeline import mark_timeline_stale as _mark_timeline_stale
            _mark_timeline_stale(db, case_id)
    except Exception:
        pass  # downstream staleness must never fail review
    db.commit()
    return {"item": _serialize(kind, row, db)}
