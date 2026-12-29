import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

ph = PasswordHasher()  # Argon2id defaults
ACCESS_MINUTES = 15
REFRESH_DAYS = 30

def hash_password(p: str) -> str: return ph.hash(p)
def verify_password(p: str, h: str) -> bool:
    try: return ph.verify(h, p)
    except VerifyMismatchError: return False
    except Exception: return False
def sha(v: str) -> str: return hashlib.sha256(v.encode()).hexdigest()
def new_token() -> str: return secrets.token_urlsafe(48)

def make_access(user_id: str) -> str:
    s = get_settings(); exp = datetime.now(UTC) + timedelta(minutes=ACCESS_MINUTES)
    return jwt.encode({"sub": user_id, "exp": exp, "type": "access"}, s.secret_key, algorithm="HS256")

def decode_access(token: str) -> str | None:
    try:
        d = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
        return d["sub"] if d.get("type") == "access" else None
    except Exception: return None
