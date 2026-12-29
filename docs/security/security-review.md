# Security review — Phase 11

## Threat model

Untrusted inputs: uploaded files, retrieved legal text, citation submissions,
arena messages. Adversaries: cross-tenant readers, cookie-ambient CSRF,
credential guessing, prompt-injection authors. Out of scope: third-party
service-side attacks, physical host compromise.

## Controls (verified by inspection + harness)

- **Auth**: bcrypt hashing, refresh rotation with reuse detection, revocation,
  password reset without enumeration, rate-limited login/reset, CSRF
  (cookie+header, bearer bypass for API clients), secure cookie flags in
  production, placeholder secrets refused at startup.
- **Authorization**: org isolation on every query, case-level roles
  (owner/admin/member/viewer), viewer read-only enforced at API, per-case ID
  validation, download/delete via `_get_doc` (no user-supplied paths).
- **Files**: extension allowlist + MIME sniffing, 25 MB default cap, page caps,
  archive-expansion and image-pixel caps, filename sanitization, tenant-scoped
  UUID storage keys, checksum dedupe (never overwrites originals), traversal
  guard in local backend.
- **Injection**: documents/judgments/arena text treated as content; benchmark
  proves an "ignore previous instructions" paragraph is analyzed, not obeyed.
  No tool execution from retrieved text; source refs validated against the
  assembled case context.
- **Jobs**: tenant scope carried into Celery tasks; retries bounded with
  backoff; idempotent re-execution (extraction, graph versions, report threads).

## Residual risks

- No WAF, IDS, or secrets manager — deployment concern, see
  `docs/operations/deployment.md`.
- S3 credentials are env-based; rotate per environment, never commit `.env`
  (gitignored).
- Legal-product risk, not auth risk: fixtures must never be presented as real
  authorities — enforced by `fixture/` labelling and `source_category` checks.
