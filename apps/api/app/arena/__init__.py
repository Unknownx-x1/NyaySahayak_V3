"""Phase 9 — Courtroom Arena.

Multi-agent adversarial preparation over a frozen, bounded, provenance-labelled
case context package. Reuses Phase 4 provider abstractions (LLM) and the Phase
8 validation pattern (verbatim quotes, allow-list refs, deterministic-first).
No LangGraph dependency exists in this codebase, so orchestration is a staged
pipeline in orchestrate.py executed inline or on the existing Celery worker —
no second orchestration architecture.
"""
DISCLAIMER = (
    "Simulation \u2014 not a judicial outcome. AI-generated arguments and questions "
    "do not represent actual judicial views, and no simulated exchange predicts "
    "how a real court will rule."
)

AGENT_ROLES = ("opposing_counsel", "bench_judge", "redteam_critic",
               "courtroom_coach")

ROLE_LABELS = {
    "opposing_counsel": "Opposing Counsel (simulated)",
    "bench_judge": "Bench Judge (simulated)",
    "redteam_critic": "Red-Team Critic (simulated)",
    "courtroom_coach": "Courtroom Coach (simulated)",
    "user": "You",
    "system": "Arena",
}
