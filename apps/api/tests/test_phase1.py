from app.api.v1.auth import LAST_RESET_TOKEN
from app.core.security import hash_password, verify_password
from tests.conftest import make_org_case, register


def test_password_hash_argon2():
    h = hash_password("secret123"); assert h.startswith("$argon2id$"); assert verify_password("secret123", h); assert not verify_password("wrong", h)

def test_register_login_logout_refresh_rotation(client):
    register(client)
    r = client.get("/api/v1/auth/me"); assert r.status_code == 200
    old_refresh = client.cookies.get("refresh_token")
    r = client.post("/api/v1/auth/refresh"); assert r.status_code == 200
    assert client.cookies.get("refresh_token") != old_refresh
    r = client.post("/api/v1/auth/refresh", cookies={"refresh_token": old_refresh}); assert r.status_code == 401  # reuse rejected + revokes all
    # login again, then logout revokes
    r = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "password123"}); assert r.status_code == 200
    csrf = client.cookies.get("csrf_token")
    r = client.post("/api/v1/auth/logout", headers={"x-csrf-token": csrf}); assert r.status_code == 200
    r = client.post("/api/v1/auth/refresh"); assert r.status_code == 401

def test_csrf_and_validation(client):
    register(client)
    r = client.post("/api/v1/organizations", json={"name": "No CSRF"}); assert r.status_code == 403
    r = client.post("/api/v1/auth/register", json={"name": "X", "email": "bad", "password": "short"}); assert r.status_code in (400, 409, 422)

def test_unauthorized_and_cross_user_isolation(client):
    _, h1 = register(client, "a@example.com")
    org, case = make_org_case(client, h1)
    client.cookies.clear()
    _, _h2 = register(client, "b@example.com")
    r = client.get(f"/api/v1/cases/{case['id']}"); assert r.status_code == 404
    r = client.get("/api/v1/cases"); assert r.json()["total"] == 0
    r = client.get(f"/api/v1/organizations/{org['id']}/members"); assert r.status_code == 403

def test_org_roles_parties_search_archive(client):
    _, h = register(client)
    _org, case = make_org_case(client, h)
    r = client.post(f"/api/v1/cases/{case['id']}/parties", json={"name": "R. Sharma", "party_type": "petitioner"}, headers=h); assert r.status_code == 201
    pid = r.json()["party"]["id"]
    r = client.patch(f"/api/v1/cases/{case['id']}/parties/{pid}", json={"contact": "delhi@example.com"}, headers=h); assert r.json()["party"]["contact"] == "delhi@example.com"
    r = client.get("/api/v1/cases?q=Sharma&case_type=civil"); assert r.json()["total"] == 1
    r = client.get("/api/v1/cases?q=nomatch"); assert r.json()["total"] == 0
    r = client.patch(f"/api/v1/cases/{case['id']}", json={"court": "Delhi High Court"}, headers=h); assert r.json()["case"]["court"] == "Delhi High Court"
    r = client.post(f"/api/v1/cases/{case['id']}/archive", headers=h); assert r.json()["case"]["status"] == "archived"
    r = client.get(f"/api/v1/cases/{case['id']}/activity"); assert len(r.json()["activity"]) >= 3
    r = client.delete(f"/api/v1/cases/{case['id']}/parties/{pid}", headers=h); assert r.status_code == 200
    r = client.delete(f"/api/v1/cases/{case['id']}", headers=h); assert r.status_code == 200
    r = client.get(f"/api/v1/cases/{case['id']}"); assert r.status_code == 404

def test_password_reset_no_enumeration(client):
    register(client)
    r1 = client.post("/api/v1/auth/forgot-password", json={"email": "a@example.com"})
    r2 = client.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.com"})
    assert r1.json() == r2.json()  # no account enumeration
    token = LAST_RESET_TOKEN["a@example.com"]
    r = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "newpassword1"}); assert r.status_code == 200
    r = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "again12345"}); assert r.status_code == 400  # single use
    client.cookies.clear()
    r = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "newpassword1"}); assert r.status_code == 200

def test_expired_and_invalid_token(client):
    r = client.get("/api/v1/auth/me", cookies={"access_token": "invalid.token.here"}); assert r.status_code == 401
    r = client.get("/api/v1/cases"); assert r.status_code == 401
