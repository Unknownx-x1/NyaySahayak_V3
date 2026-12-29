from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session as DbSession

from app.api.v1.schemas import ForgotIn, LoginIn, ProfileIn, RegisterIn, ResetIn
from app.core.config import get_settings
from app.core.deps import audit, csrf_check, get_current_user, rate_limit
from app.core.errors import AppError
from app.core.security import REFRESH_DAYS, hash_password, make_access, new_token, sha, verify_password
from app.db.models import PasswordReset, Session, User
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])
# Test delivery for password reset. Populated ONLY outside production so reset
# tokens never sit in production process memory; tests read it directly.
LAST_RESET_TOKEN: dict[str, str] = {}

def _aware(d):
    return d if d.tzinfo else d.replace(tzinfo=UTC)

def _user_out(u: User): return {"id": u.id, "email": u.email, "name": u.name}
def _set_cookies(resp: Response, access: str, refresh: str, csrf: str):
    secure = get_settings().environment == "production"
    resp.set_cookie("access_token", access, httponly=True, secure=secure, samesite="lax", max_age=900, path="/")
    resp.set_cookie("refresh_token", refresh, httponly=True, secure=secure, samesite="lax", max_age=REFRESH_DAYS * 86400, path="/api/v1/auth")
    resp.set_cookie("csrf_token", csrf, httponly=False, secure=secure, samesite="lax", max_age=REFRESH_DAYS * 86400, path="/")
def _start_session(db, user, request, resp):
    refresh = new_token(); csrf = new_token()
    db.add(Session(user_id=user.id, refresh_hash=sha(refresh), expires_at=datetime.now(UTC) + timedelta(days=REFRESH_DAYS), user_agent=request.headers.get("user-agent", "")[:300]))
    db.commit(); _set_cookies(resp, make_access(user.id), refresh, csrf)

@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, resp: Response, db: DbSession = Depends(get_db)):
    rate_limit(request, limit=20)
    if "@" not in body.email: raise AppError("validation_error", "Invalid email.", 422)
    if db.query(User).filter_by(email=body.email.lower()).first(): raise AppError("conflict", "Unable to register with these details.", 409)
    user = User(name=body.name.strip(), email=body.email.lower().strip(), hashed_password=hash_password(body.password))
    db.add(user); db.commit(); db.refresh(user); audit(db, user.id, "auth.register"); db.commit()
    _start_session(db, user, request, resp)
    return {"user": _user_out(user)}

@router.post("/login")
def login(body: LoginIn, request: Request, resp: Response, db: DbSession = Depends(get_db)):
    rate_limit(request, limit=20)
    user = db.query(User).filter_by(email=body.email.lower().strip()).first()
    if not user or not verify_password(body.password, user.hashed_password): raise AppError("unauthorized", "Invalid email or password.", 401)
    audit(db, user.id, "auth.login"); _start_session(db, user, request, resp)
    return {"user": _user_out(user)}

@router.post("/refresh")
def refresh(request: Request, resp: Response, db: DbSession = Depends(get_db)):
    rate_limit(request, limit=30)
    raw = request.cookies.get("refresh_token")
    if not raw: raise AppError("unauthorized", "No session.", 401)
    sess = db.query(Session).filter_by(refresh_hash=sha(raw)).first()
    if not sess or sess.revoked_at is not None:
        # reuse of revoked token: revoke all user sessions
        if sess: 
            db.query(Session).filter_by(user_id=sess.user_id).update({"revoked_at": datetime.now(UTC)}); db.commit()
        raise AppError("unauthorized", "Session revoked.", 401)
    if _aware(sess.expires_at) < datetime.now(UTC): raise AppError("unauthorized", "Session expired.", 401)
    sess.revoked_at = datetime.now(UTC); db.commit()  # rotation: old token dead
    user = db.get(User, sess.user_id)
    if not user: raise AppError("unauthorized", "No user.", 401)
    _start_session(db, user, request, resp)
    return {"user": _user_out(user)}

@router.post("/logout")
def logout(request: Request, resp: Response, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request)
    raw = request.cookies.get("refresh_token")
    if raw:
        sess = db.query(Session).filter_by(refresh_hash=sha(raw)).first()
        if sess: sess.revoked_at = datetime.now(UTC)
    audit(db, user.id, "auth.logout"); db.commit()
    resp.delete_cookie("access_token", path="/"); resp.delete_cookie("refresh_token", path="/api/v1/auth"); resp.delete_cookie("csrf_token", path="/")
    return {"status": "logged_out"}

@router.post("/forgot-password")
def forgot(body: ForgotIn, request: Request, db: DbSession = Depends(get_db)):
    rate_limit(request, limit=10)
    user = db.query(User).filter_by(email=body.email.lower().strip()).first()
    if user:
        token = new_token()
        db.add(PasswordReset(user_id=user.id, token_hash=sha(token), expires_at=datetime.now(UTC) + timedelta(hours=1))); db.commit()
        from app.core.config import get_settings
        if get_settings().environment != "production":
            LAST_RESET_TOKEN[user.email] = token
    return {"status": "ok", "message": "If an account exists, a reset link has been sent."}

@router.post("/reset-password")
def reset(body: ResetIn, db: DbSession = Depends(get_db)):
    rec = db.query(PasswordReset).filter_by(token_hash=sha(body.token)).first()
    if not rec or rec.used_at is not None or _aware(rec.expires_at) < datetime.now(UTC): raise AppError("validation_error", "Invalid or expired reset token.", 400)
    user = db.get(User, rec.user_id); user.hashed_password = hash_password(body.password)
    rec.used_at = datetime.now(UTC)
    db.query(Session).filter_by(user_id=user.id).update({"revoked_at": datetime.now(UTC)})  # revoke all sessions
    db.commit(); return {"status": "password_reset"}

@router.get("/me")
def me(user: User = Depends(get_current_user)): return {"user": _user_out(user)}

@router.patch("/me")
def update_me(body: ProfileIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(get_current_user)):
    csrf_check(request); user.name = body.name.strip(); db.commit(); return {"user": _user_out(user)}

