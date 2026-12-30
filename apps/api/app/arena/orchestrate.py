"""Staged multi-agent pipeline: context -> issues -> three critics -> cross-review
-> coach -> validation -> report. No LangGraph dependency exists in this
codebase, so this module is the single orchestration architecture, executed
inline or on the existing Celery worker.

Failure containment: every stage runs in try/except; a dead agent yields a
FAILED run row and the pipeline continues with the surviving peers. No output
is ever fabricated for an unavailable agent. Cancellation is cooperative: the
pipeline checks simulation status before each stage.
"""
import logging
import time
from datetime import UTC, datetime

from app.arena import DISCLAIMER

log = logging.getLogger(__name__)

STAGES = ["context", "issues", "opposing_counsel", "bench_judge",
          "redteam_critic", "cross_review", "courtroom_coach",
          "validation", "report"]
OPENING_ROLES = ("opposing_counsel", "bench_judge", "redteam_critic")
MAX_TURNS_PER_ROLE = 20
MAX_MESSAGES = 60


def _now():
    return datetime.now(UTC)


def broker_up() -> bool:
    try:
        from app.intel.orchestrate import broker_up as _up
        return _up()
    except Exception:
        return False


# ------------------------------------------------------------------ create ---

def create_simulation(db, *, org_id, user_id, case_id, sim_type="full_case",
                      title="", config=None) -> object:
    from app.db.models import ARENA_SIM_TYPES, ArenaSimulation
    if sim_type not in ARENA_SIM_TYPES:
        raise ValueError(f"Unknown simulation type '{sim_type}'.")
    sim = ArenaSimulation(organization_id=org_id, case_id=case_id,
                          user_id=user_id, sim_type=sim_type,
                          title=(title or "")[:300],
                          status="DRAFT", config=config or {},
                          issues=list((config or {}).get("issues") or [])[:10])
    db.add(sim)
    db.commit()
    db.refresh(sim)
    return sim


def assemble_and_freeze(db, sim, user_id: str) -> dict:
    """Build the bounded context package and freeze it immutably."""
    from app.arena import context as C
    from app.db.models import ArenaContextSnapshot
    package, warnings = C.assemble(db, sim.case_id, dict(sim.config or {}))
    package["_warnings"] = warnings
    version = (sim.context_version or 0) + 1
    db.add(ArenaContextSnapshot(simulation_id=sim.id, version_number=version,
                                package=package, warnings=warnings,
                                created_by=user_id))
    sim.context_version = version
    progress = dict(sim.progress or {})
    progress.pop("refresh_context", None)
    progress["stages_done"] = list(dict.fromkeys([*progress.get("stages_done", []), "context"]))
    sim.progress = progress
    db.commit()
    return {"version": version, "warnings": warnings,
            "truncated": any("truncated" in w for w in warnings)}


def derive_issues(db, sim, package: dict) -> list[str]:
    intel = package.get("intel") or {}
    issues = list(sim.issues or [])[:10]
    seen = set(issues)
    for cc in intel.get("contradictions", [])[:3]:
        s = f"Reconcile contradictory record statements ({(cc.get('reason') or 'unstated reason')[:120]})"
        if s not in seen:
            issues.append(s)
            seen.add(s)
    for t in (package.get("timeline") or {}).get("conflicts", [])[:2]:
        s = f"Resolve timeline conflict ({(t.get('reason') or '')[:120]})"
        if s not in seen:
            issues.append(s)
            seen.add(s)
    for g in (package.get("research") or {}).get("reports", [])[:2]:
        for gap in (g.get("gaps") or [])[:2]:
            s = f"Research gap: {gap[:140]}"
            if s not in seen:
                issues.append(s)
                seen.add(s)
    sim.issues = issues[:10]
    db.commit()
    return sim.issues


def _package_of(db, sim) -> dict:
    from app.db.models import ArenaContextSnapshot
    snap = (db.query(ArenaContextSnapshot)
            .filter_by(simulation_id=sim.id, version_number=sim.context_version).first())
    return dict(snap.package) if snap else {}


def _cancelled(db, sim) -> bool:
    db.refresh(sim)
    return sim.status == "CANCELLED"


def _focus(sim, extra: dict | None = None) -> dict:
    cfg = dict(sim.config or {})
    focus = {"position": cfg.get("position") or "",
             "issues": list(sim.issues or [])[:10],
             "claim_ids": list(cfg.get("claim_ids") or []),
             "expected_questions": list(cfg.get("expected_questions") or [])[:10]}
    if extra:
        focus.update(extra)
    return focus


# ------------------------------------------------------------------- stages ---

def run_stage(db, sim, role: str, turn_kind: str, focus: dict,
              peer_outputs: dict | None, user_id: str) -> object:
    """Execute one agent turn with containment. Returns the ArenaAgentRun."""
    from app.arena import agents as A
    from app.db.models import ArenaAgentRun
    from app.intel.providers import LLMTimeout
    package = _package_of(db, sim)
    run = ArenaAgentRun(simulation_id=sim.id, role=role,
                        round_number=_next_round(db, sim, role),
                        turn_kind=turn_kind, status="RUNNING",
                        context_version=sim.context_version or 1)
    db.add(run)
    db.commit()
    t0 = time.time()
    try:
        if _cancelled(db, sim):
            run.status = "CANCELLED"
            run.error_message = "Simulation cancelled before this stage."
            db.commit()
            return run
        output, meta = A.run_agent(role, package, focus, peer_outputs)
        run.output = output
        run.engine = meta.get("engine", "deterministic_v1")
        run.elapsed_ms = int((time.time() - t0) * 1000)
        run.status = "COMPLETED"
        db.commit()
        _persist_output(db, sim, run, output)
    except LLMTimeout as e:
        run.status = "TIMED_OUT"
        run.error_message = f"Agent timed out: {e}"[:500]
        run.elapsed_ms = int((time.time() - t0) * 1000)
        db.commit()
    except Exception as e:
        log.warning("arena stage %s failed: %s", role, e)
        run.status = "FAILED"
        run.error_message = f"{type(e).__name__}: {e}"[:500]
        run.elapsed_ms = int((time.time() - t0) * 1000)
        db.commit()
    _mark_progress(db, sim, role, turn_kind, run.status, run.id)
    return run


def _next_round(db, sim, role: str) -> int:
    from app.db.models import ArenaAgentRun
    n = db.query(ArenaAgentRun).filter_by(simulation_id=sim.id, role=role).count()
    return n + 1


def _mark_progress(db, sim, role: str, turn_kind: str, status: str, run_id: str):
    prog = dict(sim.progress or {})
    agents = dict(prog.get("agents") or {})
    agents[role] = {"status": status, "run_id": run_id}
    prog["agents"] = agents
    done = list(prog.get("stages_done") or [])
    stage = role if turn_kind == "opening" else turn_kind
    if turn_kind != "interactive" and stage not in done:
        done.append(stage)
    prog["stages_done"] = done
    sim.progress = prog
    db.commit()


def _persist_output(db, sim, run, output: dict):
    """Findings + source refs + conversation message from one agent output."""
    from app.arena import agents as A
    from app.db.models import ArenaFinding, ArenaMessage, ArenaSourceRef
    allow = A.allow_lists(_package_of(db, sim))
    valid_claims = set(allow["claims"])
    valid_auth = set(allow["authorities"]) | set(allow["checks"]) | set(allow["reports"])
    role, items = run.role, []
    if role == "opposing_counsel":
        items += [("challenge", c) for c in (output.get("challenges") or [])]
        items += [("evidence_gap", {"title": g[:200], "detail": g[:500]})
                  for g in (output.get("evidence_gaps") or [])]
    elif role == "bench_judge":
        items += [("question", q) for q in (output.get("questions") or [])]
    elif role == "redteam_critic":
        items += [("confirmed_issue", i) for i in (output.get("confirmed_issues") or [])]
        items += [("possible_risk", i) for i in (output.get("possible_risks") or [])]
        items += [("peer_challenge", {"title": f"Peer challenge ({a.get('agent')})",
                                      "detail": f"{a.get('point', '')[:200]} — {a.get('problem', '')[:300]}"})
                  for a in (output.get("agent_challenges") or [])]
    elif role == "courtroom_coach":
        items += [("strong_point", s) for s in (output.get("strong_points") or [])]
        items += [("question_response", q) for q in (output.get("question_responses") or [])]
        items += [("avoid", a) for a in (output.get("avoid_list") or [])]
        items += [("checklist", {"title": c[:200], "detail": c[:500]})
                  for c in (output.get("checklist") or [])]
        items += [("client_question", {"title": c[:200], "detail": c[:500]})
                  for c in (output.get("client_questions") or [])]
        items += [("research_suggestion", {"title": c[:200], "detail": c[:500]})
                  for c in (output.get("research_suggestions") or [])]
    for category, it in items:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or it.get("question") or it.get("point") or "")[:300]
        detail = str(it.get("detail") or it.get("response") or it.get("why") or "")[:2000]
        if not title and not detail:
            continue
        claim_ids = [c for c in (it.get("claim_ids") or []) if c in valid_claims]
        auth_refs = [a for a in (it.get("authority_refs") or []) if a in valid_auth]
        hyp = bool(it.get("hypothetical")) or category in (
            "evidence_gap", "checklist", "client_question", "research_suggestion")
        db.add(ArenaFinding(
            simulation_id=sim.id, agent_role=role, category=category,
            title=title, detail=detail, claim_ids=claim_ids,
            evidence_refs=[e for e in (it.get("evidence_refs") or []) if e],
            authority_refs=auth_refs, hypothetical=hyp,
            verification_status=str(it.get("verification_status") or it.get("level") or "UNVERIFIED")[:30],
            agent_run_id=run.id))
        for cid in claim_ids:
            db.add(ArenaSourceRef(simulation_id=sim.id, agent_run_id=run.id,
                                  kind="claim", ref_id=cid,
                                  label=(allow["claims"][cid].get("title") or "")[:200],
                                  locator="", available=True))
        for aid in auth_refs:
            src = allow["authorities"].get(aid) or allow["checks"].get(aid) or allow["reports"].get(aid) or {}
            db.add(ArenaSourceRef(simulation_id=sim.id, agent_run_id=run.id,
                                  kind="authority", ref_id=aid,
                                  label=str(src.get("title") or src.get("question") or aid)[:200],
                                  locator="", available=True))
    turn = _next_turn(db, sim)
    db.add(ArenaMessage(simulation_id=sim.id, role=role, turn_number=turn,
                        text=str(output.get("summary") or "")[:2000],
                        sources=[{"kind": "finding", "category": c}
                                 for c, _ in items[:10]],
                        agent_run_id=run.id))
    db.commit()


def _next_turn(db, sim) -> int:
    from app.db.models import ArenaMessage
    last = (db.query(ArenaMessage).filter_by(simulation_id=sim.id)
            .order_by(ArenaMessage.turn_number.desc()).first())
    return (last.turn_number + 1) if last else 1


# ------------------------------------------------------------- full pipeline ---

def run_full(db, sim_id: str, user_id: str) -> dict:
    """Opening pipeline through the coach + validation. Cooperative
    cancellation between stages; per-stage containment throughout."""
    from app.db.models import ArenaSimulation
    sim = db.get(ArenaSimulation, sim_id)
    if not sim:
        return {"status": "missing"}
    if sim.status in ("RUNNING", "QUEUED"):
        pass
    elif sim.status == "PAUSED":
        pass  # resume: continue from remaining stages
    elif sim.status not in ("DRAFT", "COMPLETED", "FAILED"):
        return {"status": sim.status}
    sim.status = "RUNNING"
    sim.error_message = ""
    db.commit()
    try:
        progress = sim.progress or {}
        done = set(progress.get("stages_done") or [])
        if not sim.context_version or progress.get("refresh_context"):
            assemble_and_freeze(db, sim, user_id)
            done.add("context")
        package = _package_of(db, sim)
        if "issues" not in done:
            derive_issues(db, sim, package)
            _mark_progress_raw(db, sim, "issues", {"count": len(sim.issues)})
            done.add("issues")
        peer: dict = {}
        for role in OPENING_ROLES:
            if _cancelled(db, sim):
                _skip_remaining(db, sim, [r for r in OPENING_ROLES if r not in peer])
                return {"status": "CANCELLED", "simulation_id": sim.id}
            if role in done:
                opening_output = _opening_output(db, sim, role)
                if opening_output is not None:
                    peer[role] = opening_output
                    continue
            run = run_stage(db, sim, role, "opening", _focus(sim), None, user_id)
            if run.status == "COMPLETED":
                peer[role] = run.output
            done.add(role)
        if _cancelled(db, sim):
            return {"status": "CANCELLED", "simulation_id": sim.id}
        # cross-review: red-team challenges peer assertions (bounded, single pass)
        if "cross_review" not in done:
            run_stage(db, sim, "redteam_critic", "cross_review",
                      _focus(sim), peer, user_id)
            done.add("cross_review")
        if _cancelled(db, sim):
            return {"status": "CANCELLED", "simulation_id": sim.id}
        if "courtroom_coach" not in done:
            run_stage(db, sim, "courtroom_coach", "opening", _focus(sim),
                      peer, user_id)
            done.add("courtroom_coach")
        validation = validate_outputs(db, sim)
        _mark_progress_raw(db, sim, "validation", validation)
        if sim.status != "CANCELLED":
            sim.status = "COMPLETED"
        db.commit()
        return {"status": sim.status, "simulation_id": sim.id,
                "validation": validation}
    except Exception as e:
        log.warning("arena pipeline failed: %s", e)
        sim.status = "FAILED"
        sim.error_message = f"{type(e).__name__}: {e}"[:500]
        db.commit()
        return {"status": "FAILED", "simulation_id": sim.id,
                "error": sim.error_message}


def _opening_output(db, sim, role: str) -> dict | None:
    from app.db.models import ArenaAgentRun
    run = (db.query(ArenaAgentRun).filter_by(simulation_id=sim.id, role=role,
                                           turn_kind="opening", status="COMPLETED",
                                           context_version=sim.context_version)
           .order_by(ArenaAgentRun.round_number.desc()).first())
    return dict(run.output) if run else None


def _skip_remaining(db, sim, roles: list[str]):
    from app.db.models import ArenaAgentRun
    for role in roles:
        db.add(ArenaAgentRun(simulation_id=sim.id, role=role,
                             turn_kind="opening", status="SKIPPED",
                             output={}, error_message="Skipped after cancellation.",
                             context_version=sim.context_version or 1))
    sim.status = "CANCELLED"
    db.commit()


def validate_outputs(db, sim) -> dict:
    """Re-check every persisted finding ref against the frozen context.
    Invalid refs are flagged on the finding (never silently dropped)."""
    from app.arena import agents as A
    from app.db.models import ArenaFinding
    package = _package_of(db, sim)
    allow = A.allow_lists(package)
    valid_claims = set(allow["claims"])
    valid_auth = set(allow["authorities"]) | set(allow["checks"]) | set(allow["reports"])
    checked, flagged = 0, 0
    for f in db.query(ArenaFinding).filter_by(simulation_id=sim.id).all():
        checked += 1
        bad_c = [c for c in (f.claim_ids or []) if c not in valid_claims]
        bad_a = [a for a in (f.authority_refs or []) if a not in valid_auth]
        if bad_c or bad_a:
            flagged += 1
            f.verification_status = "INVALID_REF"
            f.detail = (f.detail + f" [validation: {len(bad_c) + len(bad_a)} "
                        "reference(s) not in context]").strip()[:2200]
    db.commit()
    runs = _run_states(db, sim)
    failed = [r for r, s in runs.items() if s in ("FAILED", "TIMED_OUT")]
    return {"findings_checked": checked, "invalid_refs": flagged,
            "failed_agents": failed,
            "note": ("Unavailable agents are listed, never impersonated."
                     if failed else "All agents completed.")}


def _run_states(db, sim) -> dict:
    from app.db.models import ArenaAgentRun
    out = {}
    for r in db.query(ArenaAgentRun).filter_by(simulation_id=sim.id).all():
        out[r.role] = r.status
    return out


def _mark_progress_raw(db, sim, stage: str, payload: dict):
    prog = dict(sim.progress or {})
    done = list(prog.get("stages_done") or [])
    if stage not in done:
        done.append(stage)
    prog["stages_done"] = done
    prog[stage] = payload
    sim.progress = prog
    db.commit()


# -------------------------------------------------------------- interactive ---

def user_turn(db, sim, user, target: str, text: str) -> dict:
    """One bounded interactive turn: persist the user message, run the target
    agent once against context + conversation. Works on RUNNING/PAUSED/
    COMPLETED simulations; never on CANCELLED ones."""
    from app.db.models import ArenaAgentRun
    if sim.status == "CANCELLED":
        raise ValueError("Simulation is cancelled; start a new simulation to continue.")
    if sim.status == "DRAFT":
        raise ValueError("Start the simulation before interacting.")
    if target not in ("opposing_counsel", "bench_judge", "redteam_critic",
                      "courtroom_coach"):
        raise ValueError(f"Unknown interactive target '{target}'.")
    n_turns = db.query(ArenaAgentRun).filter_by(
        simulation_id=sim.id, role=target).count()
    if n_turns >= MAX_TURNS_PER_ROLE:
        raise ValueError(f"Turn budget exhausted for {target} ({MAX_TURNS_PER_ROLE}).")
    if db.query(__import__("app.db.models", fromlist=["ArenaMessage"]).ArenaMessage).filter_by(
            simulation_id=sim.id).count() >= MAX_MESSAGES:
        raise ValueError("Message budget exhausted for this simulation.")
    text = (text or "").strip()[:4000]
    if not text:
        raise ValueError("Message text is required.")
    turn = _next_turn(db, sim)
    from app.db.models import ArenaMessage
    db.add(ArenaMessage(simulation_id=sim.id, role="user", turn_number=turn,
                        text=text, sources=[], user_id=user.id))
    db.commit()
    focus = _focus(sim, {"user_message": text, "target": target,
                         "conversation": _recent(db, sim, 8)})
    run = run_stage(db, sim, target, "interactive", focus, None, user.id)
    db.refresh(run)
    return {"run_id": run.id, "status": run.status, "output": run.output,
            "engine": run.engine}


def _recent(db, sim, n: int) -> list[dict]:
    from app.db.models import ArenaMessage
    rows = (db.query(ArenaMessage).filter_by(simulation_id=sim.id)
            .order_by(ArenaMessage.turn_number.desc()).limit(n).all())
    return [{"role": r.role, "text": r.text[:800]} for r in reversed(rows)]


# ------------------------------------------------------------------- report ---

REPORT_SECTIONS = ["overview", "user_position", "opposing_challenges",
                   "judge_questions", "redteam_findings", "coach_guidance",
                   "strongest_arguments", "weak_arguments", "evidence_gaps",
                   "contradictions", "authorities", "citation_concerns",
                   "unresolved_questions", "further_research", "client_questions",
                   "hearing_checklist"]


def build_report(db, sim, user_id: str) -> dict:
    """Assemble the 16-section preparation report. Sourced, hypothetical and
    needs-review findings are partitioned; no outcome percentages, ever."""
    from app.db.models import ArenaFinding, ArenaReport
    findings = db.query(ArenaFinding).filter_by(simulation_id=sim.id).all()
    by_cat: dict[str, list] = {}
    for f in findings:
        by_cat.setdefault(f.category, []).append(
            {"title": f.title, "detail": f.detail, "agent": f.agent_role,
             "hypothetical": f.hypothetical,
             "verification": f.verification_status,
             "claims": f.claim_ids, "authorities": f.authority_refs})
    sourced = [f for f in findings if not f.hypothetical]
    hyp = [f for f in findings if f.hypothetical]
    review_needed = [f for f in findings
                     if f.verification_status in ("PENDING_REVIEW", "UNVERIFIED", "INVALID_REF")]
    package = _package_of(db, sim)
    pos = (sim.config or {}).get("position") or package.get("user_position") or ""
    disclaimers = [DISCLAIMER,
                   ("This report is an AI-assisted preparation aid. It does not predict "
                    "an actual court's decision and assigns no outcome probabilities.")]
    sections = {
        "overview": {"title": sim.title or f"{sim.sim_type} simulation",
                     "sim_type": sim.sim_type, "status": sim.status,
                     "issues": sim.issues or [],
                     "context_warnings": (package.get("_warnings") or []),
                     "findings_total": len(findings)},
        "user_position": {"position": pos[:2000]},
        "opposing_challenges": by_cat.get("challenge", []),
        "judge_questions": by_cat.get("question", []),
        "redteam_findings": (by_cat.get("confirmed_issue", [])
                             + by_cat.get("possible_risk", [])
                             + by_cat.get("peer_challenge", [])),
        "coach_guidance": (by_cat.get("strong_point", [])
                           + by_cat.get("question_response", [])),
        "strongest_arguments": [s for s in by_cat.get("strong_point", [])],
        "weak_arguments": by_cat.get("avoid", []),
        "evidence_gaps": by_cat.get("evidence_gap", []),
        "contradictions": [f for f in by_cat.get("confirmed_issue", [])
                            if "contradict" in (f["title"] + f["detail"]).lower()],
        "authorities": [{"label": a.get("title") or a.get("question") or a.get("id"),
                         "id": a.get("id")} for a in
                        (package.get("research") or {}).get("authorities", [])],
        "citation_concerns": [{"id": c.get("id"), "overall": c.get("overall"),
                               "dimensions": c.get("dimensions")}
                              for c in (package.get("citations") or {}).get("checks", [])
                              if c.get("overall") in ("FAILED_VERIFICATION",
                                                      "INSUFFICIENT_SOURCE",
                                                      "PARTIALLY_VERIFIED")],
        "unresolved_questions": by_cat.get("question", []),
        "further_research": (by_cat.get("research_suggestion", [])
                             + [{"title": g, "detail": ""} for g in
                                sum([r.get("gaps", []) for r in
                                     (package.get("research") or {}).get("reports", [])], [])][:6]),
        "client_questions": by_cat.get("client_question", []),
        "hearing_checklist": by_cat.get("checklist", []),
        "provenance_split": {"source_grounded": len(sourced),
                             "hypothetical": len(hyp),
                             "needs_review": len(review_needed)},
        "disclaimers": disclaimers,
    }
    version = db.query(ArenaReport).filter_by(simulation_id=sim.id).count() + 1
    rep = ArenaReport(simulation_id=sim.id, version_number=version,
                      sections=sections, generated_by=user_id)
    db.add(rep)
    db.commit()
    db.refresh(rep)
    return {"report_id": rep.id, "version": version, "sections": sections}


def queue_or_run(sim_id: str, user_id: str, db=None) -> dict:
    """Celery when the broker is up, inline otherwise. Never blocks the API on
    a long simulation without a worker available."""
    if broker_up():
        try:
            from app.worker import celery_app
            res = celery_app.send_task("run_arena_simulation", args=[sim_id, user_id])
            if getattr(res, "id", ""):
                return {"queued": True, "task_id": res.id}
        except Exception as e:
            log.warning("arena publish failed, running inline: %s", e)
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        return {"queued": False, **run_full(db, sim_id, user_id)}
    finally:
        if own:
            db.close()
