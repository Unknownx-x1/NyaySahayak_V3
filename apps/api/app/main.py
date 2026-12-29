from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.documents import router as docs_router
from app.api.v1.health import router as health_router
from app.api.v1.intelligence import router as intel_router
from app.api.v1.organizations import router as orgs_router
from app.api.v1.rag import router as rag_router
from app.api.v1.graph import router as graph_router
from app.api.v1.research import router as research_router
from app.api.v1.citations import router as citations_router
from app.api.v1.arena import router as arena_router
from app.api.v1.reports import router as reports_router
from app.api.v1.evidence import router as evidence_router
from app.api.v1.timeline import router as timeline_router
from app.core.config import get_settings, validate_production
from app.core.errors import install_handlers
from app.core.logging import setup_logging

setup_logging()
s = get_settings()
validate_production(s)
app = FastAPI(title=s.app_name)
app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
install_handlers(app)
app.include_router(health_router, prefix=s.api_v1_prefix)
app.include_router(auth_router, prefix=s.api_v1_prefix)
app.include_router(orgs_router, prefix=s.api_v1_prefix)
app.include_router(cases_router, prefix=s.api_v1_prefix)
app.include_router(docs_router, prefix=s.api_v1_prefix)
app.include_router(intel_router, prefix=s.api_v1_prefix)
app.include_router(rag_router, prefix=s.api_v1_prefix)
app.include_router(graph_router, prefix=s.api_v1_prefix)
app.include_router(evidence_router, prefix=s.api_v1_prefix)
app.include_router(timeline_router, prefix=s.api_v1_prefix)
app.include_router(research_router, prefix=s.api_v1_prefix)
app.include_router(citations_router, prefix=s.api_v1_prefix)
app.include_router(arena_router, prefix=s.api_v1_prefix)
app.include_router(reports_router, prefix=s.api_v1_prefix)
