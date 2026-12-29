import os
import uuid

from fastapi import APIRouter, Depends, Form, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session as DbSession

from app.core.config import get_settings
from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import Document, ProcessingJob, User
from app.db.session import get_db
from app.intel.orchestrate import broker_up
from app.processing import ALLOWED, detect_mime, safe_filename, sha256
from app.storage import get_storage

router = APIRouter(tags=["documents"])

def _out(d: Document, dup: bool = False):
    return {"id": d.id, "case_id": d.case_id, "organization_id": d.organization_id, "original_filename": d.original_filename, "mime_type": d.mime_type, "file_extension": d.file_extension, "file_size": d.file_size, "sha256_checksum": d.sha256_checksum, "document_category": d.document_category, "page_count": d.page_count, "processing_status": d.processing_status, "processing_error": d.processing_error, "duplicate": dup, "created_at": d.created_at.isoformat() if d.created_at else None, "processed_at": d.processed_at.isoformat() if d.processed_at else None}

def _queue(doc: Document, db: DbSession):
    doc.processing_status = "QUEUED"
    job = ProcessingJob(document_id=doc.id, job_type="extract_text", status="QUEUED"); db.add(job); db.commit()
    if not broker_up():
        return  # broker unavailable: job stays QUEUED, retry endpoint requeues later
    try:
        from app.worker import celery_app
        res = celery_app.send_task("process_document", args=[doc.id]); job.task_id = res.id or ""; db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("celery publish failed, job stays QUEUED: %s", e)

def _get_doc(db, user, document_id: str, edit: bool = False) -> Document:
    doc = db.get(Document, document_id)
    if not doc: raise AppError("not_found", "Document not found.", 404)
    require_case_access(db, doc.case_id, user, edit=edit)
    return doc

@router.post("/cases/{case_id}/documents", status_code=201)
async def upload(case_id: str, request: Request, file: UploadFile, category: str = Form(""), db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); rate_limit(request, limit=30)
    case = require_case_access(db, case_id, user, edit=True)
    s = get_settings()
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED: raise AppError("validation_error", f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED))}", 422)
    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) == 0: raise AppError("validation_error", "Empty file.", 422)
    if len(data) > limit: raise AppError("validation_error", f"File exceeds {s.max_upload_mb} MB limit.", 413)
    mime = detect_mime(data, ext)
    if mime is None or (ext != ".txt" and mime != ALLOWED[ext]): raise AppError("validation_error", "File content does not match its extension.", 422)
    digest = sha256(data)
    existing = db.query(Document).filter_by(case_id=case.id, sha256_checksum=digest).first()
    if existing: return {"document": _out(existing, dup=True)}  # never overwrite originals
    key = f"{case.organization_id}/{case.id}/{uuid.uuid4().hex}{ext}"
    stored = safe_filename(file.filename or f"upload{ext}")
    get_storage().put(key, data, mime)
    doc = Document(case_id=case.id, organization_id=case.organization_id, uploaded_by=user.id, original_filename=stored, stored_filename=stored, storage_key=key, storage_backend=s.storage_backend, mime_type=mime, file_extension=ext, file_size=len(data), sha256_checksum=digest, document_category=category[:100])
    db.add(doc); db.flush(); audit(db, user.id, "document.uploaded", org_id=case.organization_id, case_id=case.id, detail={"document_id": doc.id, "file_size": len(data)}); db.commit()
    _queue(doc, db); db.refresh(doc)
    return {"document": _out(doc)}

@router.get("/cases/{case_id}/documents")
def list_docs(case_id: str, q: str = "", status: str = "", page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100), db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    query = db.query(Document).filter_by(case_id=case.id)
    if q: query = query.filter(Document.original_filename.ilike(f"%{q}%"))
    if status: query = query.filter(Document.processing_status == status)
    total = query.count()
    rows = query.order_by(Document.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return {"documents": [_out(d) for d in rows], "total": total, "page": page, "per_page": per_page}

@router.get("/documents/{document_id}")
def get_doc(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    return {"document": _out(_get_doc(db, user, document_id))}

@router.get("/documents/{document_id}/status")
def doc_status(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    d = _get_doc(db, user, document_id)
    job = db.query(ProcessingJob).filter_by(document_id=d.id).order_by(ProcessingJob.created_at.desc()).first()
    return {"document_id": d.id, "processing_status": d.processing_status, "page_count": d.page_count, "processing_error": d.processing_error, "job": {"status": job.status, "retry_count": job.retry_count, "error_message": job.error_message} if job else None}

@router.get("/documents/{document_id}/pages")
def doc_pages(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    d = _get_doc(db, user, document_id)
    return {"pages": [{"page_number": p.page_number, "extracted_text": p.extracted_text, "extraction_method": p.extraction_method, "ocr_confidence": p.ocr_confidence, "processing_status": p.processing_status, "error_message": p.error_message} for p in d.pages], "page_count": d.page_count}

@router.get("/documents/{document_id}/preview")
def preview(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    d = _get_doc(db, user, document_id)
    data = get_storage().get(d.storage_key)
    return Response(content=data, media_type=d.mime_type, headers={"Content-Disposition": f'inline; filename="{d.original_filename}"', "Cache-Control": "private, no-store"})

@router.get("/documents/{document_id}/download")
def download(document_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    d = _get_doc(db, user, document_id)
    audit(db, user.id, "document.downloaded", org_id=d.organization_id, case_id=d.case_id, detail={"document_id": d.id}); db.commit()
    data = get_storage().get(d.storage_key)
    return Response(content=data, media_type=d.mime_type, headers={"Content-Disposition": f'attachment; filename="{d.original_filename}"', "Cache-Control": "private, no-store"})

@router.post("/documents/{document_id}/retry")
def retry(document_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    d = _get_doc(db, user, document_id, edit=True)
    latest = db.query(ProcessingJob).filter_by(document_id=d.id).order_by(ProcessingJob.created_at.desc()).first()
    retries = sum(j.retry_count for j in d.jobs) + len(d.jobs)
    if latest and latest.status == "FAILED" and retries > 10: raise AppError("conflict", "Retry limit reached.", 409)
    audit(db, user.id, "document.retried", org_id=d.organization_id, case_id=d.case_id, detail={"document_id": d.id}); _queue(d, db)
    return {"document": _out(d)}

@router.delete("/documents/{document_id}")
def delete_doc(document_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    d = _get_doc(db, user, document_id, edit=True)
    key = d.storage_key; audit(db, user.id, "document.deleted", org_id=d.organization_id, case_id=d.case_id, detail={"document_id": d.id})
    db.delete(d); db.commit(); get_storage().delete(key)
    return {"status": "deleted"}
