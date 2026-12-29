# NyaySahayak 2.0

An AI-powered litigation intelligence platform for the Indian legal ecosystem. It turns unstructured case files into structured, connected, and traceable case intelligence - case-centric, not a generic legal chatbot.

> **Status: Phase 8 complete - Citation Lab implemented, tested and documented (six-dimension verification over the Phase 7 corpus; fixtures only for live sources; see the phase roadmap below).**
> Evidence Mapping and Case Timeline are implemented, tested and documented: every claim carries a provenance-traced evidence map with workflow coverage, and every case carries a versioned chronological timeline with date-precision handling and conflict flags. See the phase roadmap below.
> The Master Case Graph is implemented, tested and documented: every case builds a versioned, provenance-traced graph of people, organizations, facts, claims, events, documents, evidence, legal references and financial records — with contradictions flagged for review, never decided. See the phase roadmap below.

## Design (Phase -1 deliverables)

- [Reference analysis](docs/phase-01/01-reference-analysis.md) - what we take (and refuse) from edesigninteractive.com, anishdesignn.com, natixial.com
- [Visual design brief](docs/phase-01/02-visual-design-brief.md) - Editorial Legal Intelligence: marketing site + workspace
- [Design system](docs/phase-01/03-design-system.md) - tokens, typography, components, state matrix
- [UX architecture](docs/phase-01/04-ux-architecture.md) - sitemap, workspace shell, key flows, trust rules
- [Design tokens (JSON)](packages/design-tokens/tokens.json) - machine-readable source of truth

## Architecture & API

- [System architecture](docs/architecture/system-architecture.md) | [Repository structure](docs/architecture/repository-structure.md) | [Database strategy](docs/architecture/database-strategy.md)
- [Auth & authorization](docs/architecture/auth-and-authorization.md) | [Phase 1 API](docs/architecture/phase1-api.md)
- [Document processing & storage](docs/architecture/document-processing.md) | [Phase 2 API](docs/architecture/phase2-api.md)
- [Document intelligence](docs/architecture/phase3-intelligence.md) | [Extraction plan](docs/architecture/phase3-plan.md)
- [RAG architecture](docs/architecture/rag-architecture.md) | [Phase 4 API](docs/architecture/phase4-api.md) | [RAG plan](docs/architecture/phase4-plan.md) | [Master Case Graph](docs/architecture/phase5-graph.md) | [Evidence & Timeline](docs/architecture/phase6-evidence-timeline.md) | [Legal Research Engine](docs/architecture/phase7-research.md) | [Citation Lab](docs/architecture/phase8-citation-lab.md)
- [Environment configuration](docs/architecture/environment-configuration.md) | [Local setup](docs/development/local-setup.md)

## Planned stack

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, Framer Motion, React Flow, D3.js, TanStack Table
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy 2.0, Alembic
- **Data/infra:** PostgreSQL + pgvector, Redis, Celery, S3-compatible storage (MinIO local), Docker Compose
- **AI:** LangGraph, provider-independent LLM/embedding/OCR interfaces, hybrid retrieval + reranking
- **Docs/AI pipeline:** PyMuPDF, Tesseract OCR (EasyOCR optional), python-docx
- **Testing:** Pytest, Vitest, Playwright

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| -1 | Design system & UX architecture | Done |
| 0 | Technical foundation (monorepo, Docker, CI, tokens to Tailwind) | Done |
| 1 | Authentication & case management | Done |
| 2 | Document ingestion & OCR | Done |
| 3 | Document intelligence (entities, facts, events) | Done |
| 4 | Case-aware RAG | Done |
| 5 | Master Case Graph | Done |
| 6 | Evidence Mapping & Timeline | Done |
| 6 | Evidence mapping & timeline | - |
| 7 | Indian legal research engine | Done |
| 8 | Six-Dimension Citation Lab | Done |
| 9 | Multi-Agent Courtroom Arena | - |
| 10 | Frontend integration & reports | - |
| 11 | Security, testing & deployment | - |

## Repository layout

```
apps/web        Next.js frontend (marketing + workspace)
apps/api        FastAPI backend (auth, orgs, cases, documents, Celery worker)
packages/ui     shadcn/ui-based component library
packages/design-tokens   Design tokens (single source of truth)
docs/           Phase, architecture and development documentation
infrastructure/ Postgres init and infra notes
```

## Run (Phase 4)

Full stack: `copy .env.example .env` then `docker compose up --build` - web http://localhost:3000, API http://localhost:8000/api/v1/health, Silo console http://localhost:9001. Open a case, go to Documents, upload files; the worker extracts pages and indexes them automatically. Then open Intelligence, press Extract on a document, and review entities, facts, claims, dates, provisions, evidence and amounts - each item links to its source page. Then open Ask Case and ask anything: answers cite their source pages, refuse when the record lacks evidence, and preserve allegations vs established facts. `LLM_PROVIDER` and `EMBEDDING_PROVIDER` default to `stub` (rules baseline + extractive cited answers); set `openai`, `gemini` or `ollama` with keys to enable the LLM enhancement pass and vector search.

Verify without Docker: `npm run build:tokens; npm run typecheck -w @nyaysahayak/web; npm run build:web; npm run test -w @nyaysahayak/web` and `cd apps/api; $env:PYTHONPATH='.'; python -m pytest -q` (uses hermetic local storage + SQLite; live Postgres/MinIO needed for `alembic upgrade head` and end-to-end processing). See [local setup](docs/development/local-setup.md).

## Trust principles (apply to every phase)

Every extracted fact keeps case ID, document ID, page, original text, method, confidence, and review status. Allegations are never silently presented as facts, citations are never invented, and AI conclusions either cite supporting evidence or are labelled as inferences.
