from datetime import UTC, datetime

from app.core.deps import audit
from app.db.models import Document, DocumentPage, ProcessingJob
from app.db.session import SessionLocal
from app.processing import extract
from app.storage import get_storage

MAX_RETRIES = 3

def _now(): return datetime.now(UTC)

def process_document(document_id: str, db=None) -> dict:
    """Process a document's pages. Pass db explicitly in tests; workers use SessionLocal."""
    own = db is None
    if own: db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc: return {"status": "missing"}
        job = ProcessingJob(document_id=doc.id, job_type="extract_text", status="RUNNING", started_at=_now())
        db.add(job); doc.processing_status = "PROCESSING"; audit(db, doc.uploaded_by, "document.processing.started", org_id=doc.organization_id, case_id=doc.case_id, detail={"document_id": doc.id}); db.commit()
        try:
            data = get_storage().get(doc.storage_key)
            pages = extract(data, doc.file_extension)
            # Idempotent: replace pages for this document atomically
            db.query(DocumentPage).filter_by(document_id=doc.id).delete()
            failed = 0
            for p in pages:
                if p.status == "FAILED": failed += 1
                db.add(DocumentPage(document_id=doc.id, page_number=p.page_number, extracted_text=p.text, extraction_method=p.method, ocr_confidence=p.confidence, processing_status=p.status, error_message=p.error))
            doc.page_count = len(pages)
            if failed == 0: doc.processing_status = "COMPLETED"; job.status = "COMPLETED"
            elif failed < len(pages): doc.processing_status = "PARTIALLY_COMPLETED"; job.status = "PARTIALLY_COMPLETED"; doc.processing_error = f"{failed} of {len(pages)} pages failed"
            else: doc.processing_status = "FAILED"; job.status = "FAILED"; doc.processing_error = pages[0].error if pages else "Extraction failed"
            doc.processed_at = _now(); job.completed_at = _now(); job.error_message = doc.processing_error
            audit(db, doc.uploaded_by, "document.processing.completed" if failed < len(pages) else "document.processing.failed", org_id=doc.organization_id, case_id=doc.case_id, detail={"document_id": doc.id, "pages": len(pages), "failed_pages": failed})
            try:
                from app.graph.build import mark_stale as _mark_graph_stale
                _mark_graph_stale(db, doc.case_id)
                from app.evidence.mapping import mark_evidence_stale as _mark_evidence_stale
                _mark_evidence_stale(db, doc.case_id)
                from app.evidence.timeline import mark_timeline_stale as _mark_timeline_stale
                _mark_timeline_stale(db, doc.case_id)
            except Exception:
                pass  # downstream staleness must never fail document processing
            db.commit()
            if failed < len(pages):
                # best-effort: keep the retrieval index in step with page text.
                # Inline when the broker is down; never fail processing over indexing.
                try:
                    from app.rag.orchestrate import queue_index_document
                    queue_index_document(doc.id, db)
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).warning("post-process indexing skipped: %s", e)
            return {"status": doc.processing_status, "pages": len(pages), "failed": failed}
        except Exception as e:
            doc.processing_status = "FAILED"; doc.processing_error = str(e)[:2000]; job.status = "FAILED"; job.error_message = doc.processing_error; job.completed_at = _now()
            audit(db, doc.uploaded_by, "document.processing.failed", org_id=doc.organization_id, case_id=doc.case_id, detail={"document_id": doc.id, "error": type(e).__name__})
            db.commit(); raise
    finally:
        if own: db.close()
