from celery import Celery

from app.core.config import get_settings

celery_app = Celery("nyaysahayak", broker=get_settings().redis_url, backend=get_settings().redis_url)
@celery_app.task(name="ping")
def ping() -> str:
    return "pong"

@celery_app.task(name="process_document", bind=True, max_retries=3)
def process_document_task(self, document_id: str):
    from app.tasks import process_document
    try:
        return process_document(document_id)
    except Exception as exc:
        if self.request.retries < 3:
            raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1)) from exc
        raise

@celery_app.task(name="index_document", bind=True, max_retries=3)
def index_document_task(self, document_id: str):
    from app.db.session import SessionLocal
    from app.rag.orchestrate import index_document
    db = SessionLocal()
    try:
        try:
            return index_document(document_id, db=db)
        except Exception as exc:
            if self.request.retries < 3:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="index_case", bind=True, max_retries=3)
def index_case_task(self, case_id: str):
    from app.db.models import Document
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        try:
            docs = (db.query(Document).filter_by(case_id=case_id)
                    .filter(Document.processing_status.in_(("COMPLETED", "PARTIALLY_COMPLETED"))).all())
            out = []
            for d in docs:
                from app.rag.orchestrate import index_document
                out.append(index_document(d.id, db=db))
            return {"status": "indexed", "documents": len(out)}
        except Exception as exc:
            if self.request.retries < 3:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="build_graph", bind=True, max_retries=2)
def build_graph_task(self, case_id: str, requested_by: str | None = None):
    from app.db.session import SessionLocal
    from app.graph.build import build_graph
    db = SessionLocal()
    try:
        try:
            return build_graph(case_id, db=db, requested_by=requested_by)
        except Exception as exc:
            if self.request.retries < 2:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="build_evidence_map", bind=True, max_retries=2)
def build_evidence_map_task(self, case_id: str, requested_by: str | None = None):
    from app.db.session import SessionLocal
    from app.evidence.mapping import build_evidence_map
    db = SessionLocal()
    try:
        try:
            return build_evidence_map(case_id, db=db, requested_by=requested_by)
        except Exception as exc:
            if self.request.retries < 2:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="build_timeline", bind=True, max_retries=2)
def build_timeline_task(self, case_id: str, requested_by: str | None = None):
    from app.db.session import SessionLocal
    from app.evidence.timeline import build_timeline
    db = SessionLocal()
    try:
        try:
            return build_timeline(case_id, db=db, requested_by=requested_by)
        except Exception as exc:
            if self.request.retries < 2:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="sync_legal_source", bind=True, max_retries=2)
def sync_legal_source_task(self, source_key: str):
    from app.db.session import SessionLocal
    from app.research.tasks import sync_source
    db = SessionLocal()
    try:
        try:
            return sync_source(source_key, db=db)
        except Exception as exc:
            if self.request.retries < 2:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="embed_legal_corpus", bind=True, max_retries=2)
def embed_legal_corpus_task(self):
    from app.db.session import SessionLocal
    from app.research.tasks import embed_legal_corpus
    db = SessionLocal()
    try:
        try:
            return embed_legal_corpus(db=db)
        except Exception as exc:
            if self.request.retries < 2:
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="run_arena_simulation", bind=True, max_retries=1)
def run_arena_simulation_task(self, simulation_id: str, user_id: str):
    from app.arena.orchestrate import run_full
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        try:
            return run_full(db, simulation_id, user_id)
        except Exception as exc:
            if self.request.retries < 1:
                raise self.retry(exc=exc, countdown=30) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="extract_intelligence", bind=True, max_retries=3)
def extract_intelligence_task(self, run_id: str):
    from app.db.models import ExtractionRun
    from app.db.session import SessionLocal
    from app.intel.orchestrate import run_extraction
    db = SessionLocal()
    try:
        run = db.get(ExtractionRun, run_id)
        if not run:
            return {"status": "missing"}
        if run.status != "QUEUED":
            return {"status": run.status, "run_id": run.id}  # idempotent: never re-execute a started run
        try:
            return run_extraction(run.document_id, db=db, requested_by=run.requested_by, run=run)
        except Exception as exc:
            if self.request.retries < 3:
                run.status = "QUEUED"  # release for retry; attempt history stays in the run row
                db.commit()
                raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1)) from exc
            raise
    finally:
        db.close()

@celery_app.task(name="generate_case_report", bind=True, max_retries=1)
def generate_case_report_task(self, report_id: str, user_id: str):
    from app.db.session import SessionLocal
    from app.reports.pipeline import generate_version
    db = SessionLocal()
    try:
        try:
            return generate_version(db, report_id, user_id)
        except Exception as exc:
            if self.request.retries < 1:
                raise self.retry(exc=exc, countdown=30) from exc
            raise
    finally:
        db.close()

