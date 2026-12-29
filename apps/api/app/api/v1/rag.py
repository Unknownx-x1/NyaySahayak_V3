"""Case-aware RAG: conversations, grounded answers, indexing lifecycle."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import (AnswerCitation, CaseConversation, ConversationMessage, Document, User)
from app.db.session import get_db
from app.rag.orchestrate import ask_question, current_version, index_document, index_status
from app.rag.schemas import AskIn, ConversationIn, ConversationPatch

router = APIRouter(tags=["rag"])


def _conv(db: DbSession, user: User, conv_id: str) -> CaseConversation:
    conv = db.get(CaseConversation, conv_id)
    if not conv or conv.user_id != user.id:
        raise AppError("not_found", "Conversation not found.", 404)
    require_case_access(db, conv.case_id, user)
    return conv


def _out_conv(db: DbSession, conv: CaseConversation) -> dict:
    n = db.query(ConversationMessage).filter_by(conversation_id=conv.id).count()
    return {"id": conv.id, "case_id": conv.case_id, "title": conv.title, "messages": n,
            "index_version": current_version(db, conv.case_id),
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None}


@router.post("/cases/{case_id}/conversations", status_code=201)
def create_conversation(case_id: str, body: ConversationIn, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=30)
    case = require_case_access(db, case_id, user)
    title = (body.title or "").strip()[:300]
    conv = CaseConversation(organization_id=case.organization_id, case_id=case.id,
                            user_id=user.id, title=title or "New conversation")
    db.add(conv)
    db.flush()
    audit(db, user.id, "rag.conversation.created", org_id=case.organization_id,
          case_id=case.id, detail={"conversation_id": conv.id})
    db.commit()
    return {"conversation": _out_conv(db, conv)}


@router.get("/cases/{case_id}/conversations")
def list_conversations(case_id: str, page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                       db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    q = (db.query(CaseConversation).filter_by(case_id=case_id, user_id=user.id)
         .order_by(CaseConversation.updated_at.desc()))
    total = q.count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    return {"total": total, "page": page, "per_page": per_page,
            "conversations": [_out_conv(db, c) for c in rows]}


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    conv = _conv(db, user, conv_id)
    return {"conversation": _out_conv(db, conv)}


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: ConversationPatch, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=30)
    conv = _conv(db, user, conv_id)
    conv.title = body.title.strip()[:300]
    audit(db, user.id, "rag.conversation.renamed", org_id=conv.organization_id,
          case_id=conv.case_id, detail={"conversation_id": conv.id})
    db.commit()
    return {"conversation": _out_conv(db, conv)}


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: str, request: Request,
                        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=30)
    conv = _conv(db, user, conv_id)
    audit(db, user.id, "rag.conversation.deleted", org_id=conv.organization_id,
          case_id=conv.case_id, detail={"conversation_id": conv.id})
    db.delete(conv)
    db.commit()
    return {"deleted": True}


@router.post("/conversations/{conv_id}/messages", status_code=201)
def ask(conv_id: str, body: AskIn, request: Request,
        db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=20)
    conv = _conv(db, user, conv_id)
    msg = ask_question(conv, body.question.strip(), user, db)
    return {"message": msg}


@router.get("/conversations/{conv_id}/messages")
def list_messages(conv_id: str, page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=100),
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    conv = _conv(db, user, conv_id)
    current = current_version(db, conv.case_id)
    q = (db.query(ConversationMessage).filter_by(conversation_id=conv.id)
         .order_by(ConversationMessage.created_at.asc()))
    total = q.count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    out = []
    for m in rows:
        d = {"id": m.id, "conversation_id": m.conversation_id, "role": m.role,
             "content": m.content, "answer": m.answer or {}, "sources": m.sources or {},
             "model": m.model, "index_version": m.index_version,
             "stale": m.index_version < current,
             "created_at": m.created_at.isoformat() if m.created_at else None}
        out.append(d)
    return {"total": total, "page": page, "per_page": per_page, "messages": out,
            "index_version": current}


@router.get("/answers/{message_id}")
def get_answer(message_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    m = db.get(ConversationMessage, message_id)
    if not m or m.role != "assistant":
        raise AppError("not_found", "Answer not found.", 404)
    conv = db.get(CaseConversation, m.conversation_id)
    if not conv or conv.user_id != user.id:
        raise AppError("not_found", "Answer not found.", 404)
    require_case_access(db, conv.case_id, user)
    cites = (db.query(AnswerCitation).filter_by(message_id=m.id)
             .order_by(AnswerCitation.created_at.asc()).all())
    return {"message_id": m.id, "answer": m.answer or {},
            "stale": m.index_version < current_version(db, conv.case_id),
            "citations": [{"id": c.id, "chunk_id": c.chunk_id, "document_id": c.document_id,
                           "document_name": c.document_name, "page_number": c.page_number,
                           "quote_text": c.quote_text, "retrieval_method": c.retrieval_method,
                           "supports_points": c.supports_points} for c in cites]}


@router.get("/answers/{message_id}/citations")
def get_answer_citations(message_id: str, db: DbSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    r = get_answer(message_id, db, user)
    return {"message_id": message_id, "citations": r["citations"], "stale": r["stale"]}


@router.post("/cases/{case_id}/index", status_code=202)
def reindex_case(case_id: str, request: Request,
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    case = require_case_access(db, case_id, user, edit=True)
    docs = (db.query(Document).filter_by(case_id=case.id)
            .filter(Document.processing_status.in_(("COMPLETED", "PARTIALLY_COMPLETED"))).all())
    queued, inline = [], []
    up = False
    try:
        from app.rag.orchestrate import broker_up
        up = broker_up()
    except Exception:
        up = False
    for d in docs:
        if up:
            try:
                from app.worker import celery_app
                res = celery_app.send_task("index_document", args=[d.id])
                queued.append({"document_id": d.id, "task_id": getattr(res, "id", "") or ""})
                continue
            except Exception:
                pass
        r = index_document(d.id, db=db)
        inline.append({"document_id": d.id, "status": r.get("status"), "chunks": r.get("chunks", 0)})
    audit(db, user.id, "rag.index.requested", org_id=case.organization_id, case_id=case.id,
          detail={"queued": len(queued), "inline": len(inline)})
    db.commit()
    return {"queued": queued, "inline": inline, "status": index_status(db, case.id)}


@router.get("/cases/{case_id}/index/status")
def get_index_status(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    return index_status(db, case_id)
