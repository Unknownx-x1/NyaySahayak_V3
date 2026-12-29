import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db.models
from app.db.session import Base, get_db
from app.main import app

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

@pytest.fixture(autouse=True)
def _db():
    from app.core.deps import _hits
    _hits.clear()  # in-memory rate limiter is per-process; isolate tests
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    def override():
        db = TestSession()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db] = override
    yield
    app.dependency_overrides.clear()

@pytest.fixture
def client(): return TestClient(app)

@pytest.fixture(autouse=True)
def _local_storage(tmp_path, monkeypatch):
    """Hermetic object storage for every test: local backend under a fresh tmp dir."""
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    from app.storage import reset_storage
    reset_storage()
    yield
    reset_storage()

def register(client, email="a@example.com", password="password123", name="Asha Rao"):
    r = client.post("/api/v1/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    csrf = client.cookies.get("csrf_token")
    return r.json()["user"], {"x-csrf-token": csrf}

def make_org_case(client, headers):
    r = client.post("/api/v1/organizations", json={"name": "Rao Chambers"}, headers=headers); assert r.status_code == 201, r.text
    org = r.json()["organization"]
    r = client.post("/api/v1/cases", json={"organization_id": org["id"], "title": "Sharma v State", "case_type": "civil", "case_number": "CS-101"}, headers=headers); assert r.status_code == 201, r.text
    return org, r.json()["case"]
