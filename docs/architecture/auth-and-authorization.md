# Auth & Authorization (Phase 1)

Argon2id password hashing (argon2-cffi). Access JWT 15 min in httpOnly cookie; refresh token 30 days, stored only as SHA-256 hash in sessions, rotated on every refresh - reuse of a revoked token revokes all user sessions. CSRF: double-submit csrf_token cookie + X-CSRF-Token header on mutations (bearer clients exempt). Tokens never touch localStorage. Rate limiting on /auth/* (in-memory, per IP+path). Password reset: single-use 1h token, identical response whether or not the account exists; dev test delivery via LAST_RESET_TOKEN (never returned by the API).

Authorization: org roles owner>admin>member>viewer; case access via org membership or explicit CasePermission (view/edit/admin); cross-tenant access returns 404/403. Delete = soft delete (retention); archive = status flag. AuditLog records auth/org/case actions.
