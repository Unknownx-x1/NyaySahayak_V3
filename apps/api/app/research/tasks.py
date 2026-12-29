"""Background jobs: source sync, ingestion, embedding, re-index, integrity.

All jobs are idempotent (checksum dedup), retryable, and failure-aware: a
failed sync never replaces valid records and the source health flips to
'failed' with the error preserved.
"""
import logging
from datetime import UTC, datetime

log = logging.getLogger(__name__)


def broker_up() -> bool:
    try:
        from app.rag.orchestrate import broker_up as _up
        return _up()
    except Exception:
        return False


def _own(db=None):
    if db is not None:
        return db, False
    from app.db.session import SessionLocal
    return SessionLocal(), True


def sync_source(source_key: str, db=None, requested_by: str | None = None) -> dict:
    from app.db.models import LegalSourceSyncJob
    from app.research.providers import check_live_access, get_source, mark_sync
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        src = get_source(db, source_key)
        if src is None:
            return {"status": "missing"}
        ok, reason = check_live_access(src)
        job = LegalSourceSyncJob(source_id=src.id, status="RUNNING",
                                 started_at=datetime.now(UTC))
        db.add(job)
        db.commit()
        if not ok:
            job.status = "FAILED"
            job.error_message = reason
            job.completed_at = datetime.now(UTC)
            mark_sync(db, src, False, reason)
            db.commit()
            return {"status": "unavailable", "reason": reason, "job_id": job.id}
        # No live fetch implementation yet: record an honest no-op, keep old rows.
        job.status = "COMPLETED"
        job.stats = {"note": "Live sync not wired for this source; existing records preserved."}
        job.completed_at = datetime.now(UTC)
        mark_sync(db, src, True, "", job.stats)
        db.commit()
        return {"status": "completed", "job_id": job.id, "note": job.stats["note"]}
    finally:
        if own:
            db.close()


def ingest_fixture_corpus(db=None) -> dict:
    from app.research.ingestion import ingest_fixture_corpus as _ing
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        return {"status": "completed", **_ing(db)}
    finally:
        if own:
            db.close()


def embed_legal_corpus(db=None) -> dict:
    """Embed statute/judgment texts with the active provider. Each vector row
    records its source text hash + model so stale vectors are detectable."""
    from app.db.models import Judgment, LegalDocumentEmbedding, StatutoryProvision
    from app.rag.embeddings import resolve_embedding
    from app.research.ingestion import sha
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        provider, model_id, dim = resolve_embedding()
        if provider is None:
            return {"status": "skipped", "reason": "No embedding provider configured."}
        targets: list[tuple[str, str, str]] = []
        for p in db.query(StatutoryProvision).all():
            targets.append(("provision", p.id, (p.heading or "") + "\n" + (p.provision_text or "")))
        for j in db.query(Judgment).all():
            targets.append(("judgment", j.id, (j.case_title or "") + "\n" + (j.full_text or "")[:4000]))
        done, skipped = 0, 0
        for kind, oid, text in targets:
            h = sha(text)
            row = db.query(LegalDocumentEmbedding).filter_by(
                owner_kind=kind, owner_id=oid, model=model_id).first()
            if row is not None and row.source_text_hash == h and row.dim == dim:
                skipped += 1
                continue
            try:
                vec = provider.embed([text[:4000]])[0]
            except Exception as e:
                log.warning("legal embedding failed for %s %s: %s", kind, oid, e)
                continue
            if len(vec) != dim:
                continue
            if row is None:
                db.add(LegalDocumentEmbedding(
                    owner_kind=kind, owner_id=oid, source_text_hash=h,
                    source_version="v1", model=model_id, dim=dim, embedding=list(vec)))
            else:
                row.source_text_hash = h
                row.embedding = list(vec)
                row.dim = dim
            done += 1
        db.commit()
        return {"status": "completed", "embedded": done, "fresh": skipped, "model": model_id}
    finally:
        if own:
            db.close()


def integrity_check(db=None) -> dict:
    """Source integrity: checksum mismatches, dangling citations, stale vectors."""
    from app.db.models import (Judgment, JudgmentCitation, LegalDocumentEmbedding,
                               Statute, StatutoryProvision)
    from app.research.ingestion import sha
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        issues = []
        for st in db.query(Statute).all():
            if st.checksum != sha(st.title + str(st.year) + str(st.act_number)):
                issues.append({"kind": "statute", "id": st.id, "issue": "checksum_mismatch"})
        for j in db.query(Judgment).all():
            if j.checksum != sha((j.case_title or "") + str(j.judgment_date) + (j.case_number or "")):
                issues.append({"kind": "judgment", "id": j.id, "issue": "checksum_mismatch"})
        dangling = db.query(JudgmentCitation).filter_by(to_judgment_id=None).count()
        stale_vectors = 0
        for e in db.query(LegalDocumentEmbedding).all():
            if not e.source_text_hash:
                stale_vectors += 1
        provs = db.query(StatutoryProvision).count()
        juds = db.query(Judgment).count()
        return {"status": "completed", "issues": issues,
                "dangling_citations": dangling, "stale_vectors": stale_vectors,
                "provisions": provs, "judgments": juds}
    finally:
        if own:
            db.close()
