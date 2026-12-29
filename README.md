# NyaySahayak 2.0

**From case files to courtroom preparation — an AI-powered legal intelligence workspace for the Indian legal ecosystem.**

[![Next.js](https://img.shields.io/badge/Next.js-15-black)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791)](https://www.postgresql.org/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB)](https://www.python.org/)

NyaySahayak turns unstructured litigation files into structured, connected, and traceable case intelligence. It is built for lawyers who prepare Indian cases: upload the record, extract what matters, research the law, verify every citation, stress-test arguments, and generate a grounded preparation report.

- Product tour: [docs/audit/final-frontend-audit.md](docs/audit/final-frontend-audit.md)
- Design system: [docs/design](docs/design)
- Evaluation: [docs/evaluation/benchmark-results.md](docs/evaluation/benchmark-results.md)
- Deployment: [docs/operations/deployment.md](docs/operations/deployment.md)

> AI-assisted legal research, document intelligence and case preparation tools. It does not replace professional legal judgment. AI-generated findings must be independently reviewed. Courtroom simulations are hypothetical and do not predict judicial outcomes.

## What it does

| Capability | What actually happens |
|---|---|
| Case management | Matters with parties, roles, archive lifecycle, and per-case access control. |
| Documents & OCR | PDF/DOCX/TXT/image ingestion with page-level text, per-page status, and originals preserved. Tesseract runs in Docker; scanned pages without OCR fail honestly. |
| Document intelligence | Deterministic rules baseline plus optional LLM pass. Facts, claims, parties, events, evidence, financials, contradictions — every item carries a verbatim quote, page number, and epistemic label, and all of it is human-reviewable. |
| Ask Case (RAG) | Keyword + full-text + structured retrieval with extractive cited answers. If the record lacks evidence, it says so instead of inventing an answer. |
| Master Case Graph | Versioned entity/fact graph with provenance, contradiction candidates, and reviews that survive regeneration. |
| Evidence mapping | Claim-to-evidence links marked explicit, suggested, or human-created; supports, challenges, contradicts, or context. |
| Timeline | Chronology with date precision, original expressions, and conflicting-date warnings. |
| Legal research | Indian statutes with version history and as-of-date applicability; judgments with paragraph provenance; fixture data is always labelled. |
| Citation Lab | Six independent dimensions — existence, identity, source, quotation, proposition, traceability. One failure can never hide behind a green badge. |
| Courtroom Arena | Opposing counsel, bench judge, red-team critic, and coach agents argue from the case record. A simulation — not a judicial outcome. |
| Reports | Professional PDF/DOCX preparation reports with provenance, review states, and disclaimers; versioned, with stale detection. |
| Multi-tenancy | Organization isolation, case-level roles (owner/admin/member/viewer), audit logging. |

## Architecture

```mermaid
flowchart LR
    subgraph web["apps/web — Next.js 15"]
        UI[Workspace UI]
    end
    subgraph api["apps/api — FastAPI"]
        REST[REST routers]
        RAG[Ask Case RAG]
        INTEL[Extraction]
        GRAPH[Graph / Evidence / Timeline]
        RES[Research / Citations]
        ARENA[Arena agents]
        REP[Reports]
    end
    subgraph data["Data & jobs"]
        PG[(PostgreSQL + pgvector)]
        REDIS[(Redis)]
        CEL[Celery worker]
        SILO[(Silo S3 storage)]
    end
    subgraph ai["Providers (optional)"]
        LLM[OpenAI / Gemini / Ollama or stub]
        EMB[Embeddings or stub]
        OCR[Tesseract OCR]
    end
    UI --> REST
    REST --> RAG & INTEL & GRAPH & RES & ARENA & REP
    REST --> PG
    RAG --> PG
    CEL --> PG
    CEL --> REDIS
    REST --> SILO
    CEL --> SILO
    INTEL --> LLM
    INTEL --> OCR
    RAG --> EMB
```

Without provider keys the platform runs fully on its rules + stub paths: extraction uses the deterministic engine, answers are extractive, and anything needing a model reports itself unavailable instead of faking results.

## Technology stack

- **Frontend:** Next.js 15, React 19, TypeScript 5, Tailwind CSS 4, workspace UI primitives in `packages/ui`, design tokens in `packages/design-tokens`, lucide-react icons. Tested with Vitest, `tsc`, ESLint.
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Celery 5, PyMuPDF, python-docx, Pillow, pytesseract, boto3. Tested with pytest, evaluated with `scripts/eval_benchmark.py`.
- **Data:** PostgreSQL 16 with pgvector, Redis, Silo-compatible S3 object storage (swap for AWS S3 via `S3_*` settings; AWS compatibility itself is not verified here).
- **AI:** provider abstractions with per-call timeouts. OpenAI (`pip install openai`) and Gemini (`pip install google-generativeai`) SDKs are optional lazy dependencies; Ollama works over HTTP with the bundled `httpx`. Defaults are stubs.

## Installation (Windows PowerShell)

Prerequisites: Docker Engine + Compose v2, Node 22, Python 3.12+.

```powershell
git clone https://github.com/Unknownx-x1/NyaySahayak_V3.git
cd NyaySahayak_V3
Copy-Item .env.example .env
docker compose up --build
```

Then, in a second shell:

```powershell
docker compose exec api alembic upgrade head
```

Migrations are explicit — nothing migrates automatically at container startup.

| Service | Address |
|---|---|
| Workspace | http://localhost:3000 |
| API health | http://localhost:8000/api/v1/health |
| API docs | http://localhost:8000/docs |
| Storage console | http://localhost:9001 |

For local development without Docker, see [docs/development/local-setup.md](docs/development/local-setup.md). Never commit `.env` (it is gitignored); production refuses placeholder secrets at startup.

## Environment variables

| Group | Key | Required | Notes |
|---|---|---|---|
| Database | `DATABASE_URL` | Yes | Postgres + pgvector. Default points at the Compose `db` service. |
| Queue | `REDIS_URL` | Yes | Compose maps it to host port 6380. |
| Storage | `STORAGE_BACKEND`, `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `LOCAL_STORAGE_DIR` | Backend + creds | `s3` in Docker, `local` for hermetic dev/test. |
| Auth | `SECRET_KEY` | Yes | Random string; placeholders rejected when `ENV=production`. |
| AI answers | `LLM_PROVIDER` (`stub`\|`openai`\|`gemini`\|`ollama`), `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | No | `stub` = extractive answers. OpenAI/Gemini need their SDK installed plus a key. |
| Embeddings | `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY`, `EMBEDDING_DIM` | No | `stub` = keyword/structured retrieval. A model/dimension mismatch is refused, never silently mixed. |
| OCR | `OCR_PROVIDER` (`tesseract`\|`stub`) | No | Tesseract ships in the API image. |
| Frontend | `NEXT_PUBLIC_API_URL`, `CORS_ORIGINS` | Yes | Must match the deployed hosts. |
| Uploads | `MAX_UPLOAD_MB`, `MAX_PAGES` | No | Defaults 25 MB / 2000 pages. |

## Project structure

```text
apps/web            Next.js workspace (30 routes: auth, dashboard, case workspace,
                    research, citations, arena, reports, org/profile)
apps/web/lib        Typed API clients + Vitest suites per module
apps/web/components Shell, case navigation, shared UI helpers
apps/api            FastAPI service (14 routers under /api/v1)
apps/api/app/intel  Extraction engine and LLM provider abstractions
apps/api/app/rag    Case-aware retrieval and grounded answers
apps/api/app/graph  Master Case Graph service
apps/api/app/research Phase 7 legal corpus (sources, statutes, judgments)
apps/api/app/arena   Phase 9 multi-agent simulation
apps/api/alembic    Migrations 0001 → 0011 (single head)
packages/ui         Shared React primitives (Button, provenance badges)
packages/design-tokens  Single source of truth (tokens.json → CSS)
scripts/eval_benchmark.py  Labelled synthetic evaluation (39 checks)
docs/               Architecture, design, development, audit, evaluation,
                    security, operations, release
```

## Database

Tenant isolation is structural: organizations own cases, and every record (documents, pages, extraction runs and items, graph versions, evidence maps, timelines, conversations, research, citation checks, simulations, reports) carries an organization or case scope enforced at query time.

- **Identity & cases:** users, organizations, memberships, cases, parties, permissions, audit log.
- **Documents:** documents, pages (page-level status), processing jobs, checksum dedupe.
- **Intelligence:** extraction runs (idempotent, retry-safe) plus item tables for entities, facts, claims, events, legal references, evidence, financials, contradictions — all with quote, page, and epistemic provenance.
- **RAG:** document chunks with index versions, conversations, messages with persisted retrieval traces.
- **Graph/evidence/timeline:** versioned snapshots; reviews and human overrides survive regeneration.
- **Legal corpus:** sources registry, statutes + provision versions, judgments + paragraphs, research queries and reports. Fixtures are labelled, never mixed with real authorities.
- **Verification & simulation:** citation checks with six dimension results and review history; arena simulations with context snapshots, agent runs, messages, findings; report threads with versions and source snapshots.

Migrations run via Alembic (`alembic upgrade head` from `apps/api`, requires Postgres with pgvector). History is linear, one head (`0011`). Never run destructive commands against a live volume; test restores in an isolated project.

## Security and trust

- Password hashing, refresh rotation with reuse detection, revocation, reset without enumeration, rate-limited auth, CSRF (cookie pair; bearer bypass for API clients), secure cookies in production.
- Organization and case scoping on every query and background task; viewer roles are read-only; downloads resolve storage keys server-side.
- Files validated (type, MIME, size, archive/image caps), names sanitized, stored under tenant-scoped UUID keys.
- Retrieved legal text and uploads are untrusted input everywhere: prompt-injection content is analyzed, never obeyed; agents have no tool access from text.
- Every material answer carries provenance. Citations are validated against retrieved originals; altered quotations and unsupported propositions fail their dimensions independently.
- Acting on failures is explicit: failed jobs stay FAILED/TIMED_OUT, stale snapshots are labelled, last-good reports are kept, and unavailable providers report as unavailable.
- Verified this release: 39/39 evaluation checks, full typecheck/lint/test/build green, no secrets in code or logs. Not verified here: live Docker/PostgreSQL runs, backup restore, and provider-backed behavior — see release readiness.

## Testing

```powershell
# Backend evaluation (hermetic, no network): 39/39 checks on labelled synthetic fixtures
python scripts/eval_benchmark.py

# Backend unit suite (hermetic SQLite; HTTP tests need loopback sockets)
cd apps/api; $env:PYTHONPATH='.'; python -m pytest -q

# Backend lint
cd apps/api; python -m ruff check .

# Frontend tests (50 tests) / typecheck / lint / production build
npm run test -w @nyaysahayak/web
npm run typecheck -w @nyaysahayak/web
npm run lint -w @nyaysahayak/web
npm run build:web

# Migration validation (needs Postgres + pgvector)
cd apps/api; alembic upgrade head
```

## Limitations

- Live Indian legal sources need authorized access and licensing review; without providers the corpus is fixture-labelled and honestly marked.
- AI output needs professional legal review. Courtroom Arena is a simulation, not a prediction.
- Vector/full-text Postgres paths and provider-backed extraction require the Docker stack and keys; the hermetic paths verified here are the rules/extractive ones.
- Production readiness is staging-gated: run the [release checklist](docs/release/release-readiness.md), the Docker end-to-end, and a backup restore before going live.

## Documentation

- [Architecture](docs/architecture) · [Design system](docs/design) · [Local setup](docs/development/local-setup.md)
- [Final frontend audit](docs/audit/final-frontend-audit.md) · [Phase 11 platform audit](docs/audit/phase11-platform-audit.md)
- [Evaluation methodology](docs/evaluation/evaluation-methodology.md) · [Benchmark results](docs/evaluation/benchmark-results.md)
- [Security review](docs/security/security-review.md)
- [Deployment](docs/operations/deployment.md) · [Backup & restore](docs/operations/backup-and-restore.md) · [Troubleshooting](docs/operations/troubleshooting.md)
- [Release readiness](docs/release/release-readiness.md)
- [Roadmap archive](docs/phase-01) (historical phase notes)

## Roadmap status

Phases -1 through 11 are implemented: foundation, auth, ingestion, intelligence, RAG, graph, evidence/timeline, legal research, Citation Lab, Courtroom Arena, integration/reports, and production hardening. This polish pass closed the frontend audit (17 issues fixed, 0 blockers found) and rewrote this README. What remains is operational, not functional: a staging Docker run, backup-restore test, provider keys, and the release gate.

## Disclaimer

NyaySahayak provides AI-assisted legal research, document intelligence and case preparation tools. It does not replace professional legal judgment. AI-generated findings must be independently reviewed. Courtroom simulations are hypothetical and do not predict judicial outcomes.
