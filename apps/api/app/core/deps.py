import time
from collections import defaultdict

from fastapi import Depends, Request
from sqlalchemy.orm import Session as DbSession

from app.core.errors import AppError
from app.core.security import decode_access
from app.db.models import Case, OrganizationMember, User
from app.db.session import get_db

_hits: dict[str, list[float]] = defaultdict(list)
def rate_limit(request: Request, limit: int = 30, window: int = 60):
    key = f"{request.client.host if request.client else 'x'}:{request.url.path}"
    now = time.time(); _hits[key] = [t for t in _hits[key] if now - t < window]
    if len(_hits[key]) >= limit: raise AppError("rate_limited", "Too many attempts. Try again shortly.", 429)
    _hits[key].append(now)

def csrf_check(request: Request):
    if request.method in ("GET", "HEAD", "OPTIONS"): return
    if request.headers.get("authorization"): return  # bearer clients are not cookie-ambient
    cookie = request.cookies.get("csrf_token"); header = request.headers.get("x-csrf-token")
    if not cookie or not header or cookie != header:
        raise AppError("csrf_failed", "CSRF validation failed.", 403)

def get_current_user(request: Request, db: DbSession = Depends(get_db)) -> User:
    token = None
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "): token = auth[7:]
    if not token: token = request.cookies.get("access_token")
    uid = decode_access(token) if token else None
    user = db.get(User, uid) if uid else None
    if not user or not user.is_active: raise AppError("unauthorized", "Authentication required.", 401)
    return user

def require_org_member(db: DbSession, org_id: str, user: User, roles: tuple[str, ...] | None = None) -> OrganizationMember:
    m = db.query(OrganizationMember).filter_by(organization_id=org_id, user_id=user.id).first()
    if not m: raise AppError("forbidden", "Not a member of this organization.", 403)
    if roles and m.role not in roles: raise AppError("forbidden", "Insufficient organization role.", 403)
    return m

def require_case_access(db: DbSession, case_id: str, user: User, edit: bool = False) -> Case:
    case = db.get(Case, case_id)
    if not case or case.deleted_at is not None: raise AppError("not_found", "Case not found.", 404)
    m = db.query(OrganizationMember).filter_by(organization_id=case.organization_id, user_id=user.id).first()
    if m:
        if edit and m.role == "viewer": raise AppError("forbidden", "Viewers cannot modify cases.", 403)
        return case
    perm = db.query(__import__("app.db.models", fromlist=["CasePermission"]).CasePermission).filter_by(case_id=case.id, user_id=user.id).first()
    if not perm: raise AppError("not_found", "Case not found.", 404)
    if edit and perm.level == "view": raise AppError("forbidden", "View-only case access.", 403)
    return case

def audit(db: DbSession, user_id, action: str, org_id=None, case_id=None, detail=None):
    from app.db.models import AuditLog
    db.add(AuditLog(user_id=user_id, organization_id=org_id, case_id=case_id, action=action, detail=detail or {}))
