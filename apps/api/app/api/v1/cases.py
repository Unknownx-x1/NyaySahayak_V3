from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session as DbSession

from app.api.v1.schemas import CaseIn, CasePatch, PartyIn, PartyPatch, PermissionIn
from app.core.deps import audit, csrf_check, get_current_user, require_case_access, require_org_member
from app.core.errors import AppError
from app.db.models import AuditLog, Case, CaseParty, CasePermission, User
from app.db.session import get_db

router = APIRouter(prefix="/cases", tags=["cases"])
def _out(c: Case): return {"id": c.id, "organization_id": c.organization_id, "title": c.title, "case_number": c.case_number, "case_type": c.case_type, "status": c.status, "jurisdiction": c.jurisdiction, "court": c.court, "description": c.description, "meta": c.meta, "created_at": c.created_at.isoformat() if c.created_at else None, "updated_at": c.updated_at.isoformat() if c.updated_at else None}

@router.post("", status_code=201)
def create_case(body: CaseIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    m = require_org_member(db, body.organization_id, user)
    if m.role == "viewer": raise AppError("forbidden", "Viewers cannot create cases.", 403)
    if body.case_type not in ("civil", "criminal", "writ", "arbitration", "other"): raise AppError("validation_error", "Invalid case_type.", 422)
    case = Case(organization_id=body.organization_id, created_by=user.id, title=body.title.strip(), case_number=body.case_number, case_type=body.case_type, jurisdiction=body.jurisdiction, court=body.court, description=body.description, meta=body.meta)
    db.add(case); db.flush(); audit(db, user.id, "case.create", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"case": _out(case)}

@router.get("")
def list_cases(q: str = "", case_type: str = "", status: str = "", organization_id: str = "", db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    org_ids = [m.organization_id for m in user.memberships]
    query = db.query(Case).filter(Case.deleted_at.is_(None))
    if organization_id:
        require_org_member(db, organization_id, user); query = query.filter(Case.organization_id == organization_id)
    else:
        perm_case_ids = [p.case_id for p in db.query(CasePermission).filter_by(user_id=user.id).all()]
        query = query.filter(or_(Case.organization_id.in_(org_ids or ["-"]), Case.id.in_(perm_case_ids or ["-"])))
    if q: query = query.filter(or_(Case.title.ilike(f"%{q}%"), Case.case_number.ilike(f"%{q}%")))
    if case_type: query = query.filter(Case.case_type == case_type)
    if status: query = query.filter(Case.status == status)
    rows = query.order_by(Case.updated_at.desc()).all()
    return {"cases": [_out(c) for c in rows], "total": len(rows)}

@router.get("/{case_id}")
def get_case(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    return {"case": _out(require_case_access(db, case_id, user))}

@router.patch("/{case_id}")
def patch_case(case_id: str, body: CasePatch, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None: setattr(case, k, v)
    audit(db, user.id, "case.update", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"case": _out(case)}

@router.post("/{case_id}/archive")
def archive_case(case_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    case.status = "archived"; audit(db, user.id, "case.archive", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"case": _out(case)}

@router.delete("/{case_id}")
def delete_case(case_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    case.deleted_at = datetime.now(UTC)  # retention: soft delete, restorable by admin process
    audit(db, user.id, "case.delete", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"status": "deleted"}

@router.get("/{case_id}/activity")
def activity(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    rows = db.query(AuditLog).filter_by(case_id=case.id).order_by(AuditLog.created_at.desc()).limit(100).all()
    return {"activity": [{"id": r.id, "action": r.action, "user_id": r.user_id, "detail": r.detail, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]}

@router.get("/{case_id}/parties")
def list_parties(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    case = require_case_access(db, case_id, user)
    return {"parties": [{"id": p.id, "name": p.name, "party_type": p.party_type, "contact": p.contact, "notes": p.notes} for p in case.parties]}

@router.post("/{case_id}/parties", status_code=201)
def add_party(case_id: str, body: PartyIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    p = CaseParty(case_id=case.id, name=body.name.strip(), party_type=body.party_type, contact=body.contact, notes=body.notes)
    db.add(p); audit(db, user.id, "case.party.add", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"party": {"id": p.id, "name": p.name, "party_type": p.party_type, "contact": p.contact, "notes": p.notes}}

@router.patch("/{case_id}/parties/{party_id}")
def patch_party(case_id: str, party_id: str, body: PartyPatch, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    p = db.query(CaseParty).filter_by(id=party_id, case_id=case.id).first()
    if not p: raise AppError("not_found", "Party not found.", 404)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None: setattr(p, k, v)
    audit(db, user.id, "case.party.update", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"party": {"id": p.id, "name": p.name, "party_type": p.party_type, "contact": p.contact, "notes": p.notes}}

@router.delete("/{case_id}/parties/{party_id}")
def delete_party(case_id: str, party_id: str, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    p = db.query(CaseParty).filter_by(id=party_id, case_id=case.id).first()
    if not p: raise AppError("not_found", "Party not found.", 404)
    db.delete(p); audit(db, user.id, "case.party.delete", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"status": "deleted"}

@router.post("/{case_id}/permissions", status_code=201)
def grant_permission(case_id: str, body: PermissionIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); case = require_case_access(db, case_id, user, edit=True)
    target = db.query(User).filter_by(email=body.email.lower().strip()).first()
    if not target: raise AppError("not_found", "No user with that email.", 404)
    if body.level not in ("view", "edit", "admin"): raise AppError("validation_error", "Invalid level.", 422)
    perm = db.query(CasePermission).filter_by(case_id=case.id, user_id=target.id).first()
    if perm: perm.level = body.level
    else: db.add(CasePermission(case_id=case.id, user_id=target.id, level=body.level, granted_by=user.id))
    audit(db, user.id, "case.permission.grant", org_id=case.organization_id, case_id=case.id); db.commit()
    return {"status": "granted"}
