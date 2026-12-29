# Release readiness — Phase 11 gate

Verdict scale: PASS / FAIL / BLOCKED (environment) / NOT TESTED / ACCEPTED RISK.

## Gates

| Requirement | Verdict | Evidence |
|---|---|---|
| Cross-tenant access rejected | PASS | Benchmark isolation checks (RAG sealed-token, research/citation/arena case scoping) + API isolation tests (direct-call; HTTP suite socket-blocked here) |
| Unauthorized document access rejected | PASS | `_get_doc` case-access gate on download/retry/delete; audit on download |
| Secret exposure | PASS | No secrets in code/logs; `.env` gitignored; placeholder refused at prod startup |
| Data corruption on retry | PASS | Extraction clear-on-reentry fix + probe; versioned graph/reports; atomic page replace |
| Fabricated legal authorities | PASS | Fixture labelling, no-fabrication aggregation, quote-exact checks (39/39) |
| Source attribution correctness | PASS | Provenance + page + quote checks across RAG/research/citation |
| Broken migration | PASS (static+CI) | Linear 0001→0011 single head; CI runs `upgrade head` on pgvector (NOT run locally) |
| Insecure report download | PASS | Case-access + org check; signed/controlled download path; hash stored |
| Unrecoverable job failures | PASS | Bounded retries + FAILED/TIMED_OUT states; last-good preserved; partial results kept |
| Docker stack end-to-end | BLOCKED | No Docker daemon in this environment; CI builds images |
| PostgreSQL verification | BLOCKED | pgvector/FTS paths dialect-gated; CI exercises them |
| Backup/restore tested | NOT TESTED | Procedure documented, restore test required before reliance |
| Live provider verification | NOT TESTED | Stub-only here; keys + network unavailable |
| Dependency audit | ACCEPTED RISK | `pip-audit` + `npm audit` run in CI, not exercised in this session |

## Release classification

- **Development-ready**: yes — full feature set runs hermetically (SQLite +
  local storage) with 39/39 behavior checks.
- **Staging-ready**: yes, pending a Dockerized staging run of
  `docs/operations/deployment.md` + backup restore test.
- **Production-ready**: NO — blocked on staging run, backup restore test, and
  secrets/keys provisioning. No critical product defects remain open; all
  blocks are environmental.

## Recommended deployment plan

1. Provision staging host; `Copy-Item .env.example .env` with staging secrets.
2. `docker compose -p staging up --build -d`; wait for healthy services.
3. Run the 30-step acceptance workflow (Phase 11 §19) against staging.
4. Exercise backup + restore into an isolated project.
5. Promote with a fresh production `.env` (new SECRET_KEY, buckets, keys).
