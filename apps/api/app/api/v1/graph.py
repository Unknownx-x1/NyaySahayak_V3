"""Phase 5 Master Case Graph API: versioned snapshots, provenance, review."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.core.deps import audit, csrf_check, get_current_user, rate_limit, require_case_access
from app.core.errors import AppError
from app.db.models import (
    GRAPH_EDGE_TYPES,
    GRAPH_NODE_TYPES,
    GRAPH_ORIGINS,
    GRAPH_REVIEW,
    Document,
    GraphEdge,
    GraphNode,
    GraphReviewOverride,
    GraphVersion,
    User,
)
from app.db.session import get_db
from app.graph.build import compute_stale
from app.graph.schemas import GraphRegenerateIn, GraphReviewIn

router = APIRouter(tags=["graph"])

MAX_NEIGHBORHOOD = 200
MAX_DEPTH = 3


def _doc_names(db: DbSession, case_id: str) -> dict[str, str]:
    return {d.id: d.original_filename for d in db.query(Document).filter_by(case_id=case_id).all()}


def _version_out(db: DbSession, v: GraphVersion, stale: bool | None = None) -> dict:
    if stale is None:
        stale = compute_stale(db, v.case_id, v) if v.status in ("CURRENT", "STALE") else False
    return {"id": v.id, "case_id": v.case_id, "version_number": v.version_number,
            "status": "STALE" if (stale and v.status == "CURRENT") else v.status,
            "stale": bool(stale), "run_ids": v.run_ids or [], "document_ids": v.document_ids or [],
            "node_count": v.node_count, "edge_count": v.edge_count, "stats": v.stats or {},
            "error_message": v.error_message,
            "created_at": v.created_at.isoformat() if v.created_at else None,
            "updated_at": v.updated_at.isoformat() if v.updated_at else None}


def _current(db: DbSession, case_id: str) -> GraphVersion | None:
    return (db.query(GraphVersion).filter_by(case_id=case_id)
            .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
            .order_by(GraphVersion.version_number.desc()).first())


def _resolve_version(db: DbSession, case_id: str, version_id: str | None) -> GraphVersion:
    if version_id:
        v = db.query(GraphVersion).filter_by(id=version_id, case_id=case_id).first()
        if not v:
            raise AppError("not_found", "Graph version not found.", 404)
        return v
    v = _current(db, case_id)
    if not v:
        # fall back to latest FAILED so the UI can show the failure state
        v = (db.query(GraphVersion).filter_by(case_id=case_id)
             .order_by(GraphVersion.version_number.desc()).first())
    if not v:
        raise AppError("not_found", "No graph snapshot for this case yet. Regenerate the graph.", 404)
    return v


def _node_out(n: GraphNode, names: dict[str, str]) -> dict:
    return {"id": n.id, "version_id": n.version_id, "node_type": n.node_type,
            "node_key": n.node_key, "label": n.label, "source_kind": n.source_kind,
            "source_id": n.source_id,
            "document_id": n.document_id,
            "document_name": names.get(n.document_id or "", ""),
            "page_number": n.page_number, "quote_text": n.quote_text,
            "extraction_run_id": n.extraction_run_id, "origin": n.origin,
            "confidence": n.confidence, "review_status": n.review_status,
            "reviewed_by": n.reviewed_by,
            "reviewed_at": n.reviewed_at.isoformat() if n.reviewed_at else None,
            "reviewer_note": n.reviewer_note, "epistemic": n.epistemic,
            "meta": n.meta or {},
            "created_at": n.created_at.isoformat() if n.created_at else None}


def _edge_out(e: GraphEdge, names: dict[str, str]) -> dict:
    return {"id": e.id, "version_id": e.version_id, "edge_type": e.edge_type,
            "edge_key": e.edge_key, "source_node_id": e.source_node_id,
            "target_node_id": e.target_node_id, "origin": e.origin,
            "confidence": e.confidence, "review_status": e.review_status,
            "reviewed_by": e.reviewed_by,
            "reviewed_at": e.reviewed_at.isoformat() if e.reviewed_at else None,
            "reviewer_note": e.reviewer_note,
            "document_id": e.document_id,
            "document_name": names.get(e.document_id or "", ""),
            "page_number": e.page_number, "quote_text": e.quote_text,
            "provenance": e.provenance or {},
            "created_at": e.created_at.isoformat() if e.created_at else None}


def _check_id(db: DbSession, case_id: str, org_id: str, doc_id: str | None, field: str):
    if doc_id and not db.query(Document).filter_by(id=doc_id, case_id=case_id).first():
        raise AppError("validation_error", f"Unknown {field} for this case.", 422)
    _ = org_id


@router.get("/cases/{case_id}/graph")
def graph_overview(case_id: str, db: DbSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    v = _current(db, case.id)
    versions_total = db.query(GraphVersion).filter_by(case_id=case.id).count()
    if not v:
        latest_failed = (db.query(GraphVersion).filter_by(case_id=case.id)
                         .order_by(GraphVersion.version_number.desc()).first())
        return {"version": _version_out(db, latest_failed) if latest_failed else None,
                "stale": False, "versions_total": versions_total,
                "type_counts": {},
                "documents": [{"id": d.id, "name": d.original_filename}
                              for d in db.query(Document).filter_by(case_id=case.id).all()],
                "hint": "No graph snapshot yet. Regenerate to build one from extracted intelligence."}
    stale = compute_stale(db, case.id, v)
    nodes = db.query(GraphNode).filter_by(version_id=v.id).all()
    type_counts: dict[str, int] = {}
    for n in nodes:
        type_counts[n.node_type] = type_counts.get(n.node_type, 0) + 1
    return {"version": _version_out(db, v, stale), "stale": stale,
            "versions_total": versions_total, "type_counts": type_counts,
            "documents": [{"id": d.id, "name": d.original_filename}
                          for d in db.query(Document).filter_by(case_id=case.id).all()],
            "hint": "Potential contradictions are review flags, not findings." if type_counts else ""}


@router.get("/cases/{case_id}/graph/versions")
def list_versions(case_id: str, db: DbSession = Depends(get_db),
                  user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    rows = (db.query(GraphVersion).filter_by(case_id=case.id)
            .order_by(GraphVersion.version_number.desc()).limit(50).all())
    return {"versions": [_version_out(db, v) for v in rows], "total": len(rows)}


@router.get("/cases/{case_id}/graph/versions/{version_id}")
def version_detail(case_id: str, version_id: str, db: DbSession = Depends(get_db),
                  user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    v = _resolve_version(db, case_id, version_id)
    return {"version": _version_out(db, v)}


@router.get("/cases/{case_id}/graph/nodes")
def list_nodes(case_id: str, version_id: str = "", node_type: str = "", origin: str = "",
               review_status: str = "", document_id: str = "", q: str = "",
               min_confidence: float = Query(0.0, ge=0.0, le=1.0),
               page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200),
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if node_type and node_type not in GRAPH_NODE_TYPES:
        raise AppError("validation_error", f"Unknown node_type '{node_type}'.", 422)
    if origin and origin not in GRAPH_ORIGINS:
        raise AppError("validation_error", f"Unknown origin '{origin}'.", 422)
    if review_status and review_status not in GRAPH_REVIEW:
        raise AppError("validation_error", f"Unknown review_status '{review_status}'.", 422)
    _check_id(db, case.id, case.organization_id, document_id or None, "document_id")
    v = _resolve_version(db, case.id, version_id or None)
    query = db.query(GraphNode).filter_by(version_id=v.id)
    if node_type:
        query = query.filter(GraphNode.node_type == node_type)
    if origin:
        query = query.filter(GraphNode.origin == origin)
    if review_status:
        query = query.filter(GraphNode.review_status == review_status)
    if document_id:
        query = query.filter(GraphNode.document_id == document_id)
    if min_confidence:
        query = query.filter(GraphNode.confidence >= min_confidence)
    if q:
        query = query.filter(GraphNode.label.ilike(f"%{q}%"))
    total = query.count()
    rows = query.order_by(GraphNode.created_at.asc()).offset((page - 1) * per_page).limit(per_page).all()
    names = _doc_names(db, case.id)
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "nodes": [_node_out(n, names) for n in rows]}


@router.get("/cases/{case_id}/graph/edges")
def list_edges(case_id: str, version_id: str = "", edge_type: str = "", origin: str = "",
               review_status: str = "", document_id: str = "",
               min_confidence: float = Query(0.0, ge=0.0, le=1.0),
               page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200),
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if edge_type and edge_type not in GRAPH_EDGE_TYPES:
        raise AppError("validation_error", f"Unknown edge_type '{edge_type}'.", 422)
    if origin and origin not in GRAPH_ORIGINS:
        raise AppError("validation_error", f"Unknown origin '{origin}'.", 422)
    if review_status and review_status not in GRAPH_REVIEW:
        raise AppError("validation_error", f"Unknown review_status '{review_status}'.", 422)
    _check_id(db, case.id, case.organization_id, document_id or None, "document_id")
    v = _resolve_version(db, case.id, version_id or None)
    query = db.query(GraphEdge).filter_by(version_id=v.id)
    if edge_type:
        query = query.filter(GraphEdge.edge_type == edge_type)
    if origin:
        query = query.filter(GraphEdge.origin == origin)
    if review_status:
        query = query.filter(GraphEdge.review_status == review_status)
    if document_id:
        query = query.filter(GraphEdge.document_id == document_id)
    if min_confidence:
        query = query.filter(GraphEdge.confidence >= min_confidence)
    total = query.count()
    rows = query.order_by(GraphEdge.created_at.asc()).offset((page - 1) * per_page).limit(per_page).all()
    names = _doc_names(db, case.id)
    return {"version": _version_out(db, v), "total": total, "page": page,
            "per_page": per_page, "edges": [_edge_out(e, names) for e in rows]}


@router.get("/cases/{case_id}/graph/nodes/{node_id}")
def node_detail(case_id: str, node_id: str, db: DbSession = Depends(get_db),
                user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    n = db.query(GraphNode).filter_by(id=node_id, case_id=case.id).first()
    if not n:
        raise AppError("not_found", "Graph node not found.", 404)
    names = _doc_names(db, case.id)
    out_e = [e for e in db.query(GraphEdge).filter(
        GraphEdge.version_id == n.version_id,
        ((GraphEdge.source_node_id == n.id) | (GraphEdge.target_node_id == n.id))).limit(50).all()]
    return {"node": _node_out(n, names),
            "edges": [_edge_out(e, names) for e in out_e],
            "version": _version_out(db, db.get(GraphVersion, n.version_id))}


@router.get("/cases/{case_id}/graph/edges/{edge_id}")
def edge_detail(case_id: str, edge_id: str, db: DbSession = Depends(get_db),
                user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    e = db.query(GraphEdge).filter_by(id=edge_id, case_id=case.id).first()
    if not e:
        raise AppError("not_found", "Graph edge not found.", 404)
    names = _doc_names(db, case.id)
    src = db.get(GraphNode, e.source_node_id)
    tgt = db.get(GraphNode, e.target_node_id)
    return {"edge": _edge_out(e, names),
            "source_node": _node_out(src, names) if src else None,
            "target_node": _node_out(tgt, names) if tgt else None,
            "version": _version_out(db, db.get(GraphVersion, e.version_id))}


@router.get("/cases/{case_id}/graph/nodes/{node_id}/neighborhood")
def neighborhood(case_id: str, node_id: str, depth: int = Query(1, ge=1, le=3),
                 limit: int = Query(100, ge=1, le=200),
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    if depth > MAX_DEPTH:
        raise AppError("validation_error", f"depth above maximum {MAX_DEPTH}.", 422)
    root = db.query(GraphNode).filter_by(id=node_id, case_id=case.id).first()
    if not root:
        raise AppError("not_found", "Graph node not found.", 404)
    names = _doc_names(db, case.id)
    seen_nodes: dict[str, GraphNode] = {root.id: root}
    seen_edges: dict[str, GraphEdge] = {}
    frontier = [root.id]
    for _ in range(depth):
        if not frontier or len(seen_nodes) >= min(limit, MAX_NEIGHBORHOOD):
            break
        batch = db.query(GraphEdge).filter(
            GraphEdge.version_id == root.version_id,
            ((GraphEdge.source_node_id.in_(frontier)) | (GraphEdge.target_node_id.in_(frontier)))).limit(
            min(limit, MAX_NEIGHBORHOOD)).all()
        if not batch:
            break
        nxt: list[str] = []
        for e in batch:
            if len(seen_nodes) >= min(limit, MAX_NEIGHBORHOOD):
                break
            seen_edges[e.id] = e
            for nid in (e.source_node_id, e.target_node_id):
                if nid not in seen_nodes:
                    n = db.get(GraphNode, nid)
                    if n is not None and n.version_id == root.version_id:
                        seen_nodes[nid] = n
                        nxt.append(nid)
        frontier = nxt
    return {"root": _node_out(root, names),
            "nodes": [_node_out(n, names) for n in seen_nodes.values()],
            "edges": [_edge_out(e, names) for e in seen_edges.values()],
            "depth": depth,
            "version": _version_out(db, db.get(GraphVersion, root.version_id))}


@router.post("/cases/{case_id}/graph/regenerate", status_code=202)
def regenerate(case_id: str, body: GraphRegenerateIn, request: Request,
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    rate_limit(request, limit=10)
    case = require_case_access(db, case_id, user, edit=True)
    running = db.query(GraphVersion).filter_by(case_id=case.id, status="GENERATING").first()
    if running:
        return {"version": _version_out(db, running), "queued": True,
                "hint": "A generation is already running for this case."}
    # Prefer the worker when the broker is reachable; otherwise build inline so
    # the request still succeeds in worker-less environments (incl. tests).
    queued = False
    try:
        from app.intel.orchestrate import broker_up as intel_up
        if intel_up():
            try:
                from app.worker import celery_app
                res = celery_app.send_task("build_graph", args=[case.id, user.id])
                queued = bool(getattr(res, "id", ""))
                if queued:
                    audit(db, user.id, "graph.regeneration.requested",
                          org_id=case.organization_id, case_id=case.id,
                          detail={"task_id": getattr(res, "id", "")})
                    db.commit()
                    return {"queued": True, "task_id": getattr(res, "id", ""),
                            "version": None,
                            "hint": "Graph regeneration queued on the worker."}
            except Exception:
                queued = False
    except Exception:
        queued = False
    if not queued:
        from app.graph.build import build_graph
        try:
            out = build_graph(case.id, db, requested_by=user.id, reason=body.reason or "")
        except ValueError as ve:
            raise AppError("conflict", str(ve), 409)
        except Exception as exc:
            raise AppError("internal_error", f"Graph generation failed: {type(exc).__name__}", 500)
        v = db.get(GraphVersion, out["version_id"])
        audit(db, user.id, "graph.regenerated", org_id=case.organization_id,
              case_id=case.id, detail={"version_id": v.id, "version_number": v.version_number,
                                       "nodes": v.node_count, "edges": v.edge_count,
                                       "reused": out.get("reused", False)})
        db.commit()
        return {"version": _version_out(db, v), "queued": False, "reused": out.get("reused", False)}


def _apply_review(db, case, user, kind: str, key: str, body: GraphReviewIn,
                  row, version_id: str):
    before = row.review_status
    if body.action == "accept":
        row.review_status = "ACCEPTED"
    elif body.action == "reject":
        row.review_status = "REJECTED"
    elif body.action == "needs_clarification":
        row.review_status = "NEEDS_CLARIFICATION"
    else:  # correct: snapshot label changes + override preserves it across rebuilds
        if not body.corrected_label.strip():
            raise AppError("validation_error", "correct requires a non-empty corrected_label.", 422)
        row.review_status = "CORRECTED"
        if kind == "node":
            row.label = body.corrected_label.strip()[:500]
    row.reviewed_by = user.id
    row.reviewed_at = datetime.now(UTC)
    row.reviewer_note = body.note[:2000]
    ovr = db.query(GraphReviewOverride).filter_by(case_id=case.id, target_kind=kind,
                                                  target_key=key).first()
    if ovr is None:
        ovr = GraphReviewOverride(organization_id=case.organization_id, case_id=case.id,
                                 target_kind=kind, target_key=key, reviewed_by=user.id)
        db.add(ovr)
    ovr.review_status = row.review_status
    ovr.reviewer_note = body.note[:2000]
    ovr.reviewed_by = user.id
    ovr.corrected_label = (body.corrected_label.strip()[:500] if body.action == "correct" and kind == "node" else "")
    audit(db, user.id, f"graph.{kind}.reviewed", org_id=case.organization_id,
          case_id=case.id, detail={"version_id": version_id, "target_key": key,
                                   "action": body.action, "before": before,
                                   "original_preserved": True})
    db.commit()


@router.patch("/cases/{case_id}/graph/nodes/{node_id}")
def review_node(case_id: str, node_id: str, body: GraphReviewIn, request: Request,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    n = db.query(GraphNode).filter_by(id=node_id, case_id=case.id).first()
    if not n:
        raise AppError("not_found", "Graph node not found.", 404)
    _apply_review(db, case, user, "node", n.node_key, body, n, n.version_id)
    return {"node": _node_out(db.get(GraphNode, n.id), _doc_names(db, case.id))}


@router.patch("/cases/{case_id}/graph/edges/{edge_id}")
def review_edge(case_id: str, edge_id: str, body: GraphReviewIn, request: Request,
                db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    case = require_case_access(db, case_id, user, edit=True)
    e = db.query(GraphEdge).filter_by(id=edge_id, case_id=case.id).first()
    if not e:
        raise AppError("not_found", "Graph edge not found.", 404)
    if body.action == "correct" and not body.corrected_label.strip():
        raise AppError("validation_error", "Edges support accept/reject; correct needs review via source intelligence.", 422)
    if body.action == "correct":
        # Edge structure is derived; corrections are recorded as review notes.
        before = e.review_status
        e.review_status = "CORRECTED"
        e.reviewed_by = user.id
        e.reviewed_at = datetime.now(UTC)
        e.reviewer_note = f"[correction] {body.corrected_label.strip()[:500]} {body.note[:1500]}".strip()[:2000]
        ovr = db.query(GraphReviewOverride).filter_by(case_id=case.id, target_kind="edge",
                                                      target_key=e.edge_key).first()
        if ovr is None:
            ovr = GraphReviewOverride(organization_id=case.organization_id, case_id=case.id,
                                     target_kind="edge", target_key=e.edge_key, reviewed_by=user.id)
            db.add(ovr)
        ovr.review_status = "CORRECTED"
        ovr.reviewer_note = e.reviewer_note
        ovr.reviewed_by = user.id
        audit(db, user.id, "graph.edge.reviewed", org_id=case.organization_id,
              case_id=case.id, detail={"version_id": e.version_id, "target_key": e.edge_key,
                                       "action": body.action, "before": before,
                                       "original_preserved": True})
        db.commit()
        return {"edge": _edge_out(db.get(GraphEdge, e.id), _doc_names(db, case.id))}
    _apply_review(db, case, user, "edge", e.edge_key, body, e, e.version_id)
    return {"edge": _edge_out(db.get(GraphEdge, e.id), _doc_names(db, case.id))}
