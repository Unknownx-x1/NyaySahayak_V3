"""Indexing lifecycle + ask pipeline. Indexing is idempotent (delete + recreate doc
chunks); asking never writes to the index. All work is scoped to one case."""
import logging
from datetime import UTC, datetime

from sqlalchemy import func

log = logging.getLogger(__name__)


def _now():
    return datetime.now(UTC)


def _is_pg(db) -> bool:
    try:
        return db.bind.dialect.name == "postgresql"
    except Exception:
        return False


def broker_up() -> bool:
    from app.intel.orchestrate import broker_up as _up
    return _up()


def queue_index_document(document_id: str, db) -> str:
    """Enqueue (document_id) reindex; falls back to inline when the broker is down."""
    from app.db.models import Document
    from app.worker import celery_app
    doc = db.get(Document, document_id)
    if not doc:
        return "missing"
    if not broker_up():
        return index_document(document_id, db=db)["status"]
    try:
        res = celery_app.send_task("index_document", args=[document_id])
        return getattr(res, "id", "") or "queued"
    except Exception as e:
        log.warning("index publish failed, running inline: %s", e)
        return index_document(document_id, db=db)["status"]


def _bump_version(db, case_id: str, stats: dict) -> int:
    from app.db.models import CaseIndexState
    st = db.query(CaseIndexState).filter_by(case_id=case_id).first()
    if st is None:
        st = CaseIndexState(case_id=case_id, version=1, stats=stats)
        db.add(st)
    else:
        st.version += 1
        st.stats = stats
    db.commit()
    return st.version


def current_version(db, case_id: str) -> int:
    from app.db.models import CaseIndexState
    st = db.query(CaseIndexState).filter_by(case_id=case_id).first()
    return st.version if st else 0


def index_document(document_id: str, db=None) -> dict:
    """Chunk one document's COMPLETED pages, (re)embed with the active provider.
    Idempotent: existing chunks/embeddings for the document are replaced."""
    from app.core.config import get_settings
    from app.db.models import ChunkEmbedding, Document, DocumentChunk, DocumentPage
    from app.rag.chunking import chunk_document
    from app.rag.embeddings import resolve_embedding
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            return {"status": "missing"}
        s = get_settings()
        pages = (db.query(DocumentPage).filter_by(document_id=doc.id)
                 .order_by(DocumentPage.page_number).all())
        # replace (dedup-safe reindex)
        old_ids = [c.id for c in db.query(DocumentChunk.id).filter_by(document_id=doc.id).all()]
        if old_ids:
            db.query(ChunkEmbedding).filter(ChunkEmbedding.chunk_id.in_(old_ids)).delete(synchronize_session=False)
            db.query(DocumentChunk).filter_by(document_id=doc.id).delete()
        drafts = chunk_document(pages, s.rag_chunk_chars, s.rag_chunk_overlap)
        pg = _is_pg(db)
        for d in drafts:
            row = DocumentChunk(organization_id=doc.organization_id, case_id=doc.case_id,
                                document_id=doc.id, page_number=d.page_number, page_ref_id=d.page_ref_id,
                                chunk_index=d.chunk_index, char_start=d.char_start, char_end=d.char_end,
                                heading=d.heading[:500], chunk_text=d.chunk_text,
                                extraction_method=d.extraction_method, index_version=1)
            if pg:
                row.tsv = func.to_tsvector("english", d.chunk_text)
            db.add(row)
        db.flush()
        # commit chunks first: a later embedding failure must never wipe the text index
        db.commit()
        chunks = db.query(DocumentChunk).filter_by(document_id=doc.id).order_by(DocumentChunk.chunk_index).all()
        provider, model_id, dim = resolve_embedding()
        embedded = 0
        if provider is not None and chunks:
            try:
                vecs = provider.embed([c.chunk_text for c in chunks])
                if vecs and len(vecs[0]) != dim:
                    raise ValueError(f"provider returned dim {len(vecs[0])}, expected {dim}")
                for c, v in zip(chunks, vecs):
                    if len(v) != dim:
                        continue
                    db.add(ChunkEmbedding(chunk_id=c.id, model=model_id, dim=dim, embedding=list(v)))
                    embedded += 1
                db.commit()
            except Exception as e:
                log.warning("embedding failed for doc %s (keyword retrieval unaffected): %s", doc.id, e)
                db.rollback()
                # chunks stand; vectors stay absent so nothing fake is ever searched
        case_chunks = db.query(DocumentChunk).filter_by(case_id=doc.case_id).count()
        case_embedded = (db.query(ChunkEmbedding)
                         .join(DocumentChunk, ChunkEmbedding.chunk_id == DocumentChunk.id)
                         .filter(DocumentChunk.case_id == doc.case_id).count())
        stats = {"documents_indexed": db.query(DocumentChunk.document_id)
                 .filter_by(case_id=doc.case_id).distinct().count(),
                 "chunks": case_chunks, "embedded": case_embedded, "model": model_id,
                 "dim": dim if provider else 0}
        version = _bump_version(db, doc.case_id, stats)
        db.commit()
        return {"status": "indexed", "chunks": len(chunks), "embedded": embedded,
                "model": model_id, "version": version}
    finally:
        if own:
            db.close()


def index_status(db, case_id: str) -> dict:
    from app.db.models import ChunkEmbedding, Document, DocumentChunk
    docs = db.query(Document).filter_by(case_id=case_id).all()
    per_doc = []
    total_chunks = 0
    total_embedded = 0
    for d in docs:
        n = db.query(DocumentChunk).filter_by(document_id=d.id).count()
        e = (db.query(ChunkEmbedding).join(DocumentChunk, ChunkEmbedding.chunk_id == DocumentChunk.id)
             .filter(DocumentChunk.document_id == d.id).count())
        total_chunks += n
        total_embedded += e
        per_doc.append({"document_id": d.id, "filename": d.original_filename,
                        "processing_status": d.processing_status, "chunks": n, "embedded": e,
                        "indexed": n > 0})
    return {"version": current_version(db, case_id), "documents": len(docs),
            "chunks": total_chunks, "embedded": total_embedded, "per_document": per_doc}


def ask_question(conv, question: str, user, db) -> dict:
    """Full pipeline: classify -> embed query -> hybrid retrieve -> generate ->
    validate -> persist user+assistant messages + citation rows. Returns the
    serialized assistant message."""
    from app.core.config import get_settings
    from app.core.deps import audit
    from app.db.models import (AnswerCitation, Case, ConversationMessage, DocumentPage)
    from app.rag.answers import build_context, extractive_answer, llm_answer, validate_answer
    from app.rag.embeddings import EmbeddingError, resolve_embedding
    from app.rag.query import classify
    from app.rag.retrieval import doc_name_map, retrieve
    s = get_settings()
    case = db.get(Case, conv.case_id)
    qinfo = classify(question)
    provider, model_id, dim = resolve_embedding()
    vec = None
    llm = None
    engine = "extractive_v1"
    if provider is not None:
        try:
            vec = provider.embed([question])[0]
            if len(vec) != dim:
                vec = None
        except EmbeddingError as e:
            log.warning("query embedding failed, keyword fallback: %s", e)
            vec = None
    try:
        from app.intel.providers import get_llm_provider
        llm, engine = get_llm_provider()
    except Exception:
        llm, engine = None, "extractive_v1"
    names = doc_name_map(db, case.id)
    cands, debug = retrieve(db, case, qinfo, vec, model_id, dim, names,
                            top_k=s.rag_top_k, rrf_k=s.rag_rrf_k)
    live_pages: dict[str, set] = {}
    for doc_id in {c.document_id for c in cands}:
        live_pages[doc_id] = {p for (p,) in db.query(DocumentPage.page_number).filter_by(document_id=doc_id).all()}
    block_note = _relevance_block(db, case, qinfo, cands, debug)
    if block_note is not None:
        out = {"answer": "The uploaded case material does not contain sufficient evidence to answer this question.",
               "key_points": [], "citations": [],
               "limitations": [block_note, "No general legal knowledge was used to fill the gap."],
               "epistemic_notes": ["Unestablished by available documents."],
               "insufficient_evidence": True}
    elif not cands:
        out = extractive_answer(question, [], {}, live_pages, names, "extractive_v1: no retrieval results.")
    elif llm is not None:
        context, refs = build_context(cands, s.rag_max_context_chars)
        try:
            parsed = llm_answer(question, context, llm, n_points=6)
            out = validate_answer(parsed, refs, live_pages, names)
            if out["insufficient_evidence"] and parsed.insufficient_evidence is False:
                # one stricter regeneration attempt before giving up
                parsed2 = llm_answer(question + "\n\nCite ONLY the provided [Sn] sources with verbatim quotes.",
                                     context, llm, n_points=6)
                out = validate_answer(parsed2, refs, live_pages, names)
        except Exception as e:
            log.warning("LLM answer failed, extractive fallback: %s", e)
            _, refs = build_context(cands, s.rag_max_context_chars)
            out = extractive_answer(question, cands, refs, live_pages, names,
                                    f"extractive_v1: answer model failed ({type(e).__name__}).")
    else:
        _, refs = build_context(cands, s.rag_max_context_chars)
        out = extractive_answer(question, cands, refs, live_pages, names,
                                "extractive_v1: no language model configured.")
    version = current_version(db, case.id)
    umsg = ConversationMessage(conversation_id=conv.id, role="user", content=question[:2000],
                               model="", index_version=version)
    db.add(umsg)
    db.flush()
    trace = [{"key": c.key, "methods": c.methods, "ranks": c.ranks,
              "rrf": round(c.rrf, 6), "score": round(c.score, 6),
              "document_id": c.document_id, "page_number": c.page_number} for c in cands]
    amsg = ConversationMessage(conversation_id=conv.id, role="assistant", content=out["answer"],
                               answer=out, sources={"candidates": trace, "debug": debug,
                                                    "query": {"category": qinfo["category"]},
                                                    "engine": engine},
                               model=engine, index_version=version)
    db.add(amsg)
    db.flush()
    for cit in out["citations"]:
        db.add(AnswerCitation(message_id=amsg.id, chunk_id=cit.get("chunk_id", "") or "",
                              document_id=cit.get("document_id", ""),
                              document_name=cit.get("document_name", "")[:300],
                              page_number=cit.get("page_number"),
                              quote_text=cit.get("supporting_text", "")[:2000],
                              retrieval_method=cit.get("retrieval_method", "")[:60],
                              supports_points=cit.get("supports_points", [])))
    audit(db, user.id, "rag.asked", org_id=conv.organization_id, case_id=conv.case_id,
          detail={"conversation_id": conv.id, "q_chars": len(question),
                  "candidates": len(cands), "citations": len(out["citations"]),
                  "insufficient": out["insufficient_evidence"], "engine": engine,
                  "category": qinfo["category"]})
    db.commit()
    db.refresh(amsg)
    return _serialize_message(amsg, version)


FLOOR_EXEMPT_CATEGORIES = {"CONTRADICTION_LOOKUP", "CROSS_DOCUMENT_COMPARISON", "DOCUMENT_SUMMARY"}
RELEVANCE_FLOOR = 0.5


def _relevance_block(db, case, qinfo: dict, cands, debug: dict) -> str | None:
    """Refuse to answer when the question cannot be grounded.

    - Page references that do not exist anywhere in the case -> blocked (never invent pages).
    - Otherwise blocked when no method found anything decent: no structured/FTS/vector
      support AND best lexical score below RELEVANCE_FLOOR. Comparison and summary
      questions are exempt: they legitimately match weakly across documents.
    """
    pages = qinfo.get("pages") or []
    if pages:
        from app.db.models import Document, DocumentPage
        doc_ids = [d.id for d in db.query(Document.id).filter_by(case_id=case.id).all()]
        have: set[int] = set()
        if doc_ids:
            have = {p for (p,) in db.query(DocumentPage.page_number)
                    .filter(DocumentPage.document_id.in_(doc_ids)).all()}
        if not (set(pages) & have):
            return (f"The question refers to page(s) {', '.join(map(str, pages))}, which do not "
                    f"exist in the uploaded case material ({len(have)} page(s) on record).")
    if not cands or qinfo.get("category") in FLOOR_EXEMPT_CATEGORIES:
        return None
    supported = any("structured" in c.methods or "fts" in c.methods or "vector" in c.methods
                    for c in cands)
    # <= is deliberate: a bare half-overlap with no phrase, literal, document-name,
    # structured, FTS or vector support is too weak to ground a legal answer.
    if not supported and (debug.get("max_kw_score") or 0) <= RELEVANCE_FLOOR:
        return (f"No retrieved passage is sufficiently relevant (best lexical score "
                f"{debug.get('max_kw_score')} at or below the {RELEVANCE_FLOOR} relevance floor).")
    return None


def _serialize_message(m, current_version: int) -> dict:
    return {"id": m.id, "conversation_id": m.conversation_id, "role": m.role,
            "content": m.content, "answer": m.answer or {}, "sources": m.sources or {},
            "model": m.model, "index_version": m.index_version,
            "stale": m.index_version < current_version,
            "created_at": m.created_at.isoformat() if m.created_at else None}
