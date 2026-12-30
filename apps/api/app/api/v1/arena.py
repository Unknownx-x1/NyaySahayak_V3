"""Phase 9 Courtroom Arena API: simulations, interactive turns, reports."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session as DbSession

from app.arena import AGENT_ROLES, DISCLAIMER
from app.arena.orchestrate import STAGES
from app.core.deps import (audit, csrf_check, get_current_user, rate_limit,
                           require_case_access)
from app.core.errors import AppError
from app.db.models import (ARENA_SIM_TYPES, ARENA_STATUS, ArenaAgentRun,
                           ArenaContextSnapshot, ArenaFinding, ArenaMessage,
                           ArenaReport, ArenaSimulation, ArenaSourceRef,
                           CaseSavedAuthority, Document, ExtractedClaim,
                           ExtractedEvent, User)
from app.db.session import get_db

router = APIRouter(tags=["arena"])

READ_ROLES = ("opposing_counsel", "bench_judge", "redteam_critic", "courtroom_coach")
INTERACTIVE_TARGETS = ("opposing_counsel", "bench_judge", "redteam_critic", "courtroom_coach")


def _sim_out(s: ArenaSimulation) -> dict:
    return {"id": s.id, "organization_id": s.organization_id, "case_id": s.case_id,
            "sim_type": s.sim_type, "title": s.title, "status": s.status,
            "issues": s.issues or [], "progress": s.progress or {},
            "error_message": s.error_message,
            "context_version": s.context_version,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None}


def _get_sim(db, sim_id: str, user: User, edit: bool = False) -> ArenaSimulation:
    sim = db.get(ArenaSimulation, sim_id)
    if not sim:
        raise AppError("not_found", "Simulation not found.", 404)
    require_case_access(db, sim.case_id, user, edit=edit)
    return sim


def _validate_config_refs(db, case_id: str, config: dict) -> dict:
    """Every referenced claim/document/authority/event must belong to the case."""
    invalid: dict[str, list] = {}
    pairs = [("claim_ids", ExtractedClaim, "claims"),
             ("document_ids", Document, "documents"),
             ("event_ids", ExtractedEvent, "events"),
             ("authority_ids", CaseSavedAuthority, "authorities")]
    for key, model, _label in pairs:
        ids = list(dict.fromkeys(config.get(key) or []))
        if not ids:
            continue
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
            raise AppError("validation_error", f"{key} must be a list of ids.", 422)
        rows = db.query(model).filter(model.id.in_(ids)).all()
        mine = {r.id for r in rows if r.case_id == case_id}
        missing = [i for i in ids if i not in mine]
        if missing:
            invalid[key] = missing
    return invalid


# ------------------------------------------------------------------ create ---

@router.post("/arena/simulations", status_code=201)
def create_simulation(body: dict, request: Request,
                      db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    csrf_check(request)
    rate_limit(request, limit=15)
    case_id = (body.get("case_id") or "").strip()
    if not case_id:
        raise AppError("validation_error", "case_id is required.", 422)
    case = require_case_access(db, case_id, user, edit=True)
    sim_type = (body.get("sim_type") or "full_case").strip()
    if sim_type not in ARENA_SIM_TYPES:
        raise AppError("validation_error", f"Unknown simulation type '{sim_type}'.", 422)
    config = body.get("config") or {}
    if not isinstance(config, dict):
        raise AppError("validation_error", "config must be an object.", 422)
    for k in ("position", "expected_questions"):
        if k in body:
            config[k] = body[k]
    invalid = _validate_config_refs(db, case.id, config)
    if invalid:
        raise AppError("validation_error",
                       f"References outside this case: {invalid}.", 422)
    sim = O.create_simulation(db, org_id=case.organization_id, user_id=user.id,
                              case_id=case.id, sim_type=sim_type,
                              title=body.get("title") or "",
                              config=config)
    audit(db, user.id, "arena.simulation.created", org_id=case.organization_id,
          case_id=case.id, detail={"simulation_id": sim.id, "sim_type": sim_type})
    db.commit()
    db.refresh(sim)
    return {"simulation": _sim_out(sim), "disclaimer": DISCLAIMER}


@router.get("/arena/simulations")
def list_simulations(case_id: str = "", status: str = "",
                     page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                     db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    if status and status not in ARENA_STATUS:
        raise AppError("validation_error", f"Unknown status '{status}'.", 422)
    if case_id:
        case = require_case_access(db, case_id, user)
        q = db.query(ArenaSimulation).filter_by(case_id=case.id)
    else:
        from app.db.models import OrganizationMember
        org_ids = [m.organization_id for m in
                   db.query(OrganizationMember).filter_by(user_id=user.id).all()]
        q = db.query(ArenaSimulation).filter(ArenaSimulation.organization_id.in_(org_ids)) if org_ids else db.query(ArenaSimulation).filter(False)
    if status:
        q = q.filter(ArenaSimulation.status == status)
    total = q.count()
    rows = q.order_by(ArenaSimulation.updated_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    counts: dict[str, int] = {}
    for s in ARENA_STATUS:
        counts[s] = q.filter(ArenaSimulation.status == s).count()
    return {"total": total, "page": page, "per_page": per_page,
            "counts": counts, "simulations": [_sim_out(r) for r in rows]}


@router.get("/cases/{case_id}/arena")
def case_simulations(case_id: str,
                     page: int = Query(1, ge=1), per_page: int = Query(20, ge=1, le=100),
                     db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    q = db.query(ArenaSimulation).filter_by(case_id=case.id)
    total = q.count()
    rows = q.order_by(ArenaSimulation.updated_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return {"total": total, "page": page, "per_page": per_page,
            "simulations": [_sim_out(r) for r in rows]}


@router.get("/arena/simulations/{sim_id}")
def get_simulation(sim_id: str, db: DbSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user)
    snaps = db.query(ArenaContextSnapshot).filter_by(simulation_id=sim.id).order_by(
        ArenaContextSnapshot.version_number.desc()).all()
    latest = snaps[0] if snaps else None
    warnings = (latest.warnings if latest else []) or []
    pkg = dict(latest.package) if latest else {}
    preview = {"case": pkg.get("case"), "issues": sim.issues,
               "counts": {k: (len(v) if isinstance(v, list) else len(v or []))
                          for k, v in
                          {"claims": ((pkg.get("intel") or {}).get("claims") or []),
                           "facts": ((pkg.get("intel") or {}).get("facts") or []),
                           "documents": pkg.get("documents") or [],
                           "authorities": (pkg.get("research") or {}).get("authorities") or [],
                           "citation_checks": (pkg.get("citations") or {}).get("checks") or []}.items()}}
    return {"simulation": _sim_out(sim), "config": sim.config or {},
            "context_version": sim.context_version,
            "context_preview": preview, "warnings": warnings,
            "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------- lifecycle ---

@router.post("/arena/simulations/{sim_id}/start", status_code=202)
def start_simulation(sim_id: str, body: dict, request: Request,
                     db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=10)
    _ = body
    if sim.status in ("RUNNING", "QUEUED"):
        return {"simulation": _sim_out(sim), "state": "already_running"}
    if sim.status == "CANCELLED":
        raise AppError("validation_error",
                       "Simulation was cancelled; create a new one to re-run.", 422)
    if sim.status == "COMPLETED":
        # reopening: new context freeze, pipeline resumes remaining stages
        sim.progress = {"refresh_context": True}
    sim.status = "QUEUED"
    db.commit()
    res = O.queue_or_run(sim.id, user.id, db=db)
    if res.get("queued"):
        audit(db, user.id, "arena.simulation.queued", org_id=sim.organization_id,
              case_id=sim.case_id, detail={"simulation_id": sim.id})
        db.commit()
        db.refresh(sim)
        return {"simulation": _sim_out(sim), "state": "queued", "task_id": res.get("task_id")}
    db.refresh(sim)
    audit(db, user.id, "arena.simulation.completed" if sim.status == "COMPLETED" else "arena.simulation.run",
          org_id=sim.organization_id, case_id=sim.case_id,
          detail={"simulation_id": sim.id, "status": sim.status})
    db.commit()
    return {"simulation": _sim_out(sim), "state": sim.status.lower(),
            "run": {k: v for k, v in res.items() if k != "status"},
            "disclaimer": DISCLAIMER}


@router.get("/arena/simulations/{sim_id}/status")
def simulation_status(sim_id: str, db: DbSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user)
    runs = db.query(ArenaAgentRun).filter_by(simulation_id=sim.id).order_by(
        ArenaAgentRun.round_number.asc()).all()
    by_role: dict[str, dict] = {}
    for r in runs:
        by_role[r.role] = {"status": r.status, "turn_kind": r.turn_kind,
                           "round": r.round_number, "engine": r.engine,
                           "elapsed_ms": r.elapsed_ms,
                           "error": r.error_message if r.status in ("FAILED", "TIMED_OUT") else ""}
    return {"simulation_id": sim.id, "status": sim.status,
            "progress": sim.progress or {}, "agents": by_role,
            "stages": STAGES, "disclaimer": DISCLAIMER}


@router.post("/arena/simulations/{sim_id}/pause")
def pause_simulation(sim_id: str, body: dict, request: Request,
                     db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=20)
    _ = body
    if sim.status not in ("RUNNING", "QUEUED"):
        raise AppError("validation_error",
                       f"Only a running simulation can be paused (status {sim.status}).", 422)
    sim.status = "PAUSED"
    audit(db, user.id, "arena.simulation.paused", org_id=sim.organization_id,
          case_id=sim.case_id, detail={"simulation_id": sim.id})
    db.commit()
    return {"simulation": _sim_out(sim)}


@router.post("/arena/simulations/{sim_id}/resume", status_code=202)
def resume_simulation(sim_id: str, body: dict, request: Request,
                      db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=10)
    _ = body
    if sim.status != "PAUSED":
        raise AppError("validation_error",
                       f"Only a paused simulation can be resumed (status {sim.status}).", 422)
    sim.status = "QUEUED"
    db.commit()
    res = O.queue_or_run(sim.id, user.id, db=db)
    db.refresh(sim)
    audit(db, user.id, "arena.simulation.resumed", org_id=sim.organization_id,
          case_id=sim.case_id, detail={"simulation_id": sim.id})
    db.commit()
    return {"simulation": _sim_out(sim),
            "state": "queued" if res.get("queued") else sim.status.lower()}


@router.post("/arena/simulations/{sim_id}/cancel")
def cancel_simulation(sim_id: str, body: dict, request: Request,
                      db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=20)
    _ = body
    if sim.status in ("COMPLETED", "CANCELLED"):
        raise AppError("validation_error", f"Simulation is already {sim.status}.", 422)
    sim.status = "CANCELLED"
    sim.cancelled_by = user.id
    audit(db, user.id, "arena.simulation.cancelled", org_id=sim.organization_id,
          case_id=sim.case_id, detail={"simulation_id": sim.id})
    db.commit()
    return {"simulation": _sim_out(sim)}


@router.post("/arena/simulations/{sim_id}/end")
def end_simulation(sim_id: str, body: dict, request: Request,
                   db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=10)
    _ = body
    if sim.status == "CANCELLED":
        raise AppError("validation_error", "Cancelled simulations cannot be ended.", 422)
    rep = O.build_report(db, sim, user.id)
    sim.status = "COMPLETED"
    prog = dict(sim.progress or {})
    done = list(prog.get("stages_done") or [])
    if "report" not in done:
        done.append("report")
    prog["stages_done"] = done
    sim.progress = prog
    audit(db, user.id, "arena.report.generated", org_id=sim.organization_id,
          case_id=sim.case_id,
          detail={"simulation_id": sim.id, "report_id": rep["report_id"],
                  "version": rep["version"]})
    db.commit()
    db.refresh(sim)
    return {"simulation": _sim_out(sim), "report": rep, "disclaimer": DISCLAIMER}


# --------------------------------------------------------------- interact ---

@router.get("/arena/simulations/{sim_id}/agents")
def agent_runs(sim_id: str, role: str = "",
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user)
    q = db.query(ArenaAgentRun).filter_by(simulation_id=sim.id)
    if role:
        if role not in AGENT_ROLES:
            raise AppError("validation_error", f"Unknown role '{role}'.", 422)
        q = q.filter_by(role=role)
    rows = q.order_by(ArenaAgentRun.round_number.asc()).all()
    return {"simulation_id": sim.id,
            "runs": [{"id": r.id, "role": r.role, "round": r.round_number,
                      "turn_kind": r.turn_kind, "status": r.status,
                      "output": r.output, "error": r.error_message,
                      "elapsed_ms": r.elapsed_ms, "engine": r.engine,
                      "context_version": r.context_version,
                      "created_at": r.created_at.isoformat() if r.created_at else None}
                     for r in rows]}


@router.get("/arena/simulations/{sim_id}/messages")
def list_messages(sim_id: str, db: DbSession = Depends(get_db),
                  user: User = Depends(get_current_user)):
    from app.arena import ROLE_LABELS
    sim = _get_sim(db, sim_id, user)
    rows = db.query(ArenaMessage).filter_by(simulation_id=sim.id).order_by(
        ArenaMessage.turn_number.asc()).all()
    return {"simulation_id": sim.id, "labels": ROLE_LABELS,
            "messages": [{"id": m.id, "role": m.role, "turn": m.turn_number,
                          "text": m.text, "sources": m.sources,
                          "agent_run_id": m.agent_run_id,
                          "created_at": m.created_at.isoformat() if m.created_at else None}
                         for m in rows]}


@router.post("/arena/simulations/{sim_id}/messages", status_code=201)
def post_message(sim_id: str, body: dict, request: Request,
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=30)
    target = (body.get("target") or "").strip()
    text = (body.get("text") or "")
    if target not in INTERACTIVE_TARGETS:
        raise AppError("validation_error",
                       f"target must be one of {', '.join(INTERACTIVE_TARGETS)}.", 422)
    try:
        res = O.user_turn(db, sim, user, target, text)
    except ValueError as e:
        raise AppError("validation_error", str(e), 422)
    audit(db, user.id, "arena.message.sent", org_id=sim.organization_id,
          case_id=sim.case_id,
          detail={"simulation_id": sim.id, "target": target,
                  "run_id": res["run_id"], "status": res["status"]})
    db.commit()
    return {**res, "disclaimer": DISCLAIMER}


@router.post("/arena/simulations/{sim_id}/review", status_code=201)
def agent_review(sim_id: str, body: dict, request: Request,
                 db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user, edit=True)
    csrf_check(request)
    rate_limit(request, limit=15)
    role = (body.get("role") or "").strip()
    if role not in INTERACTIVE_TARGETS:
        raise AppError("validation_error",
                       f"role must be one of {', '.join(INTERACTIVE_TARGETS)}.", 422)
    if sim.status not in ("RUNNING", "PAUSED", "COMPLETED", "DRAFT", "QUEUED"):
        raise AppError("validation_error", f"Cannot review in status {sim.status}.", 422)
    prompt = (body.get("prompt") or body.get("focus") or "").strip()[:2000]
    if not prompt:
        raise AppError("validation_error", "prompt is required.", 422)
    focus = O._focus(sim, {"review_request": prompt})
    run = O.run_stage(db, sim, role, "interactive", focus, None, user.id)
    turn = O._next_turn(db, sim)
    from app.db.models import ArenaMessage
    db.add(ArenaMessage(simulation_id=sim.id, role="user", turn_number=turn,
                        text=f"Review request for {role}: {prompt}",
                        sources=[], user_id=user.id))
    db.commit()
    audit(db, user.id, "arena.review.requested", org_id=sim.organization_id,
          case_id=sim.case_id,
          detail={"simulation_id": sim.id, "role": role, "run_id": run.id})
    db.commit()
    return {"run_id": run.id, "status": run.status, "output": run.output,
            "engine": run.engine, "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------- findings ---

@router.get("/arena/simulations/{sim_id}/findings")
def list_findings(sim_id: str, category: str = "", hypothetical: str = "",
                  db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    sim = _get_sim(db, sim_id, user)
    q = db.query(ArenaFinding).filter_by(simulation_id=sim.id)
    if category:
        q = q.filter_by(category=category)
    if hypothetical in ("true", "false"):
        q = q.filter_by(hypothetical=(hypothetical == "true"))
    rows = q.order_by(ArenaFinding.created_at.asc()).all()
    grounded = [r for r in rows if not r.hypothetical]
    hyp = [r for r in rows if r.hypothetical]
    review_needed = [r for r in rows if r.verification_status in (
        "PENDING_REVIEW", "UNVERIFIED", "INVALID_REF")]

    def _out(f):
        return {"id": f.id, "agent_role": f.agent_role, "category": f.category,
                "title": f.title, "detail": f.detail,
                "claim_ids": f.claim_ids, "evidence_refs": f.evidence_refs,
                "authority_refs": f.authority_refs,
                "hypothetical": f.hypothetical,
                "verification_status": f.verification_status,
                "agent_run_id": f.agent_run_id}
    return {"simulation_id": sim.id, "total": len(rows),
            "split": {"source_grounded": len(grounded), "hypothetical": len(hyp),
                      "needs_review": len(review_needed)},
            "findings": [_out(r) for r in rows]}


@router.get("/arena/simulations/{sim_id}/sources")
def list_sources(sim_id: str, db: DbSession = Depends(get_db),
                 user: User = Depends(get_current_user)):
    from app.db.models import (CaseSavedAuthority, CitationCheck,
                               ExtractedClaim, LegalResearchReport)
    sim = _get_sim(db, sim_id, user)
    rows = db.query(ArenaSourceRef).filter_by(simulation_id=sim.id).all()

    def _target(r: ArenaSourceRef) -> dict:
        # Resolve the ref to a concrete workspace target so the frontend can
        # deep-link without guessing. Unknown refs stay unlinked, never faked.
        if r.kind == "claim":
            claim = db.query(ExtractedClaim).filter_by(id=r.ref_id, case_id=sim.case_id).first()
            if claim is not None:
                return {"target_type": "claim", "target_id": claim.id}
        if r.kind == "authority":
            saved = db.query(CaseSavedAuthority).filter_by(id=r.ref_id, case_id=sim.case_id).first()
            if saved is not None:
                return {"target_type": "saved_authority", "target_id": saved.id,
                        "authority_kind": saved.authority_kind,
                        "authority_id": saved.authority_id}
            check = db.query(CitationCheck).filter_by(id=r.ref_id, case_id=sim.case_id).first()
            if check is not None:
                return {"target_type": "citation_check", "target_id": check.id}
            rep = db.query(LegalResearchReport).filter_by(id=r.ref_id, case_id=sim.case_id).first()
            if rep is not None:
                return {"target_type": "research_report", "target_id": rep.id}
        return {"target_type": "unknown", "target_id": r.ref_id}

    return {"simulation_id": sim.id, "total": len(rows),
            "sources": [{"id": r.id, "kind": r.kind, "ref_id": r.ref_id,
                         "label": r.label, "locator": r.locator,
                         "available": r.available,
                         "agent_run_id": r.agent_run_id,
                         **_target(r)} for r in rows],
            "note": "Unavailable sources are listed, never substituted."}


@router.get("/arena/simulations/{sim_id}/report")
def get_report(sim_id: str, version: int = 0,
               db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.arena import orchestrate as O
    sim = _get_sim(db, sim_id, user)
    q = db.query(ArenaReport).filter_by(simulation_id=sim.id)
    rep = q.filter_by(version_number=version).first() if version else q.order_by(
        ArenaReport.version_number.desc()).first()
    if not rep:
        raise AppError("not_found", "No report generated yet. End the simulation first.", 404)
    return {"simulation_id": sim.id, "report_id": rep.id,
            "version": rep.version_number,
            "sections": rep.sections,
            "section_order": O.REPORT_SECTIONS,
            "generated_at": rep.created_at.isoformat() if rep.created_at else None,
            "disclaimer": DISCLAIMER}
