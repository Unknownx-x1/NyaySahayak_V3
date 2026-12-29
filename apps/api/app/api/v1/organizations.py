from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session as DbSession

from app.api.v1.schemas import MemberIn, OrgIn
from app.core.deps import audit, csrf_check, get_current_user, require_org_member
from app.core.errors import AppError
from app.db.models import Organization, OrganizationMember, User
from app.db.session import get_db

router = APIRouter(prefix="/organizations", tags=["organizations"])
def _out(o: Organization, role: str | None = None): return {"id": o.id, "name": o.name, "created_by": o.created_by, "role": role}

@router.post("", status_code=201)
def create_org(body: OrgIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    org = Organization(name=body.name.strip(), created_by=user.id); db.add(org); db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner")); audit(db, user.id, "org.create", org_id=org.id); db.commit()
    return {"organization": _out(org, "owner")}

@router.get("")
def list_orgs(db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(OrganizationMember).filter_by(user_id=user.id).all()
    return {"organizations": [_out(m.organization, m.role) for m in rows]}

@router.get("/{org_id}")
def get_org(org_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    m = require_org_member(db, org_id, user); return {"organization": _out(m.organization, m.role)}

@router.get("/{org_id}/members")
def members(org_id: str, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_org_member(db, org_id, user)
    rows = db.query(OrganizationMember).filter_by(organization_id=org_id).all()
    return {"members": [{"id": r.id, "user_id": r.user_id, "email": r.user.email, "name": r.user.name, "role": r.role} for r in rows]}

@router.post("/{org_id}/members", status_code=201)
def add_member(org_id: str, body: MemberIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); require_org_member(db, org_id, user, roles=("owner", "admin"))
    if body.role not in ("admin", "member", "viewer"): raise AppError("validation_error", "Invalid role.", 422)
    target = db.query(User).filter_by(email=body.email.lower().strip()).first()
    if not target: raise AppError("not_found", "No user with that email.", 404)
    if db.query(OrganizationMember).filter_by(organization_id=org_id, user_id=target.id).first(): raise AppError("conflict", "Already a member.", 409)
    m = OrganizationMember(organization_id=org_id, user_id=target.id, role=body.role); db.add(m); audit(db, user.id, "org.member.add", org_id=org_id); db.commit()
    return {"member": {"id": m.id, "user_id": target.id, "email": target.email, "role": m.role}}
