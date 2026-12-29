import redis as redis_lib
from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal

router = APIRouter(tags=["health"])

@router.get("/health")
def health():
    return {"status": "ok", "service": "nyaysahayak-api"}

@router.get("/health/ready")
def ready():
    checks = {}
    try:
        db = SessionLocal(); db.execute(text("SELECT 1")); db.close(); checks["database"] = "ok"
    except Exception as e: checks["database"] = f"error: {e}"
    try:
        redis_lib.from_url(get_settings().redis_url).ping(); checks["redis"] = "ok"
    except Exception as e: checks["redis"] = f"error: {e}"
    ok = all(v == "ok" for v in checks.values())
    return {"status": "ready" if ok else "degraded", "checks": checks}
