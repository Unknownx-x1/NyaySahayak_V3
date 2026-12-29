# Phase 1 API Contract (/api/v1)

Auth: POST register(201) login logout refresh forgot-password reset-password; GET/PATCH /auth/me.
Organizations: POST/GET /organizations; GET /organizations/{id}; GET/POST /organizations/{id}/members (owner/admin).
Cases: POST/GET /cases?q=&case_type=&status=&organization_id=; GET/PATCH/DELETE /cases/{id}; POST /cases/{id}/archive; GET /cases/{id}/activity; GET/POST /cases/{id}/parties; PATCH/DELETE /cases/{id}/parties/{pid}; POST /cases/{id}/permissions.
Errors: {error:{code,message}}. Schema: users, organizations, organization_members(uq org+user), sessions(refresh_hash unique), password_resets, cases(org FK, soft delete), case_parties, case_permissions(uq case+user), audit_logs. Migration 0002.
