"""Bounded, provenance-labelled context assembly for Courtroom Arena.

Pulls from Phases 1,2,3,5,6,7,8. Never dumps the database: every section is
top-N capped and the serialized package is truncated to a char budget with an
explicit warning. Every item carries its provenance tier so agents (and the
lawyer) can tell uploaded material from extracted intel, human review,
external authority, and gaps.
"""
import json
import logging

log = logging.getLogger(__name__)

# provenance tiers
UPLOADED = "uploaded_material"
EXTRACTED = "extracted_intel"
REVIEWED = "human_reviewed_intel"
AUTHORITY = "external_authority"

CAPS = {"claims": 10, "facts": 15, "events": 10, "entities": 15,
        "legal_refs": 10, "contradictions": 10, "documents": 8,
        "graph_nodes": 30, "graph_edges": 30, "evidence_links": 30,
        "timeline": 20, "reports": 3, "authorities": 10, "citation_checks": 10}


def _budget() -> int:
    try:
        from app.core.config import get_settings
        return int(getattr(get_settings(), "intel_max_chars_per_call", 12000) or 12000)
    except Exception:
        return 12000


def _latest_run_ids(db, case_id: str) -> list[str]:
    from app.api.v1.intelligence import _latest_run_ids as _ids
    try:
        return _ids(db, case_id) or []
    except Exception as e:
        log.warning("arena: run ids failed: %s", e)
        return []


def assemble(db, case_id: str, config: dict | None = None) -> tuple[dict, list[str]]:
    """Returns (package, warnings). Package sections are capped; provenance on
    every item; unknown/missing areas become warnings, never silent gaps."""
    from app.db.models import Case, CaseParty, Document
    config = config or {}
    warnings: list[str] = []
    sel_claims = set(config.get("claim_ids") or [])
    sel_docs = set(config.get("document_ids") or [])
    sel_events = set(config.get("event_ids") or [])
    sel_auth = set(config.get("authority_ids") or [])

    case = db.get(Case, case_id)
    if not case:
        return {"has_case": False}, ["Case not found."]
    pkg: dict = {
        "has_case": True,
        "case": {"id": case.id, "title": case.title, "case_type": case.case_type,
                 "court": case.court, "jurisdiction": case.jurisdiction,
                 "status": case.status},
        "user_position": (config.get("position") or "")[:2000],
        "focus_issues": list(config.get("issues") or [])[:10],
        "expected_questions": list(config.get("expected_questions") or [])[:10],
    }
    parties = db.query(CaseParty).filter_by(case_id=case.id).limit(20).all()
    pkg["parties"] = [{"id": p.id, "name": p.name, "party_type": p.party_type,
                       "provenance": UPLOADED} for p in parties]

    run_ids = _latest_run_ids(db, case_id)
    if not run_ids:
        warnings.append("No extracted intelligence available; agents work from documents and metadata only.")
    pkg["intel"] = _intel(db, case_id, run_ids, sel_claims, sel_events, warnings)

    docs_q = db.query(Document).filter_by(case_id=case.id)
    if sel_docs:
        docs_q = docs_q.filter(Document.id.in_(sel_docs))
    docs = docs_q.limit(CAPS["documents"] + 1).all()
    if len(docs) > CAPS["documents"]:
        warnings.append(f"Document list capped at {CAPS['documents']}; select specific documents to focus.")
        docs = docs[:CAPS["documents"]]
    pkg["documents"] = [{"id": d.id, "name": d.original_filename,
                         "status": d.processing_status, "pages": d.page_count,
                         "provenance": UPLOADED} for d in docs]

    pkg["graph"] = _graph(db, case_id, warnings)
    pkg["evidence"] = _evidence(db, case_id, warnings)
    pkg["timeline"] = _timeline(db, case_id, warnings)
    pkg["research"] = _research(db, case_id, sel_auth, warnings)
    pkg["citations"] = _citations(db, case_id, warnings)

    # hard budget with explicit truncation marker
    blob = json.dumps(pkg, default=str)
    budget = _budget()
    if len(blob) > budget:
        pkg = _truncate(pkg, budget)
        warnings.append("Context package exceeded the per-simulation budget and was truncated; "
                        "narrow the selected claims/documents for deeper coverage.")
    return pkg, warnings


def _intel(db, case_id, run_ids, sel_claims, sel_events, warnings) -> dict:
    from app.db.models import (ContradictionCandidate, ExtractedClaim,
                               ExtractedEntity, ExtractedEvent, ExtractedFact,
                               LegalReference)
    out: dict = {"claims": [], "facts": [], "events": [], "entities": [],
                 "legal_refs": [], "contradictions": []}
    if not run_ids:
        return out
    try:
        q = db.query(ExtractedClaim).filter(
            ExtractedClaim.case_id == case_id,
            ExtractedClaim.extraction_run_id.in_(run_ids))
        if sel_claims:
            q = q.filter(ExtractedClaim.id.in_(sel_claims))
        for c in q.limit(CAPS["claims"]).all():
            out["claims"].append({"id": c.id, "title": c.title,
                                 "description": (c.description or "")[:400],
                                 "claimant": c.claimant, "kind": c.claim_kind,
                                 "relief": (c.relief_requested or "")[:200],
                                 "page": c.page_number,
                                 "quote": (c.quote_text or "")[:300],
                                 "confidence": c.confidence,
                                 "review": c.review_status,
                                 "provenance": REVIEWED if c.review_status in ("ACCEPTED", "CORRECTED") else EXTRACTED})
        q = db.query(ExtractedFact).filter(
            ExtractedFact.case_id == case_id,
            ExtractedFact.extraction_run_id.in_(run_ids)).limit(CAPS["facts"])
        for f in q.all():
            out["facts"].append({"id": f.id, "text": (f.statement_text or "")[:300],
                                 "epistemic": f.epistemic,
                                 "attributed_to": f.attributed_to,
                                 "page": f.page_number,
                                 "quote": (f.quote_text or "")[:300],
                                 "review": f.review_status,
                                 "provenance": REVIEWED if f.review_status in ("ACCEPTED", "CORRECTED") else EXTRACTED})
        q = db.query(ExtractedEvent).filter(
            ExtractedEvent.case_id == case_id,
            ExtractedEvent.extraction_run_id.in_(run_ids))
        if sel_events:
            q = q.filter(ExtractedEvent.id.in_(sel_events))
        for e in q.limit(CAPS["events"]).all():
            out["events"].append({"id": e.id, "description": (e.description or "")[:300],
                                  "date_as_written": e.date_as_written,
                                  "normalized_date": e.normalized_date,
                                  "precision": e.date_precision,
                                  "page": e.page_number,
                                  "provenance": EXTRACTED})
        for n in db.query(ExtractedEntity).filter(
                ExtractedEntity.case_id == case_id,
                ExtractedEntity.extraction_run_id.in_(run_ids)).limit(CAPS["entities"]).all():
            out["entities"].append({"id": n.id, "name": n.name_as_written,
                                    "category": n.category,
                                    "provenance": EXTRACTED})
        for r in db.query(LegalReference).filter(
                LegalReference.case_id == case_id,
                LegalReference.extraction_run_id.in_(run_ids)).limit(CAPS["legal_refs"]).all():
            out["legal_refs"].append({"id": r.id, "act": r.act_name,
                                      "provision": r.provision,
                                      "case_name": r.case_name,
                                      "citation": r.citation_string,
                                      "page": r.page_number,
                                      "provenance": EXTRACTED})
        for c in db.query(ContradictionCandidate).filter(
                ContradictionCandidate.case_id == case_id,
                ContradictionCandidate.extraction_run_id.in_(run_ids)).limit(
                CAPS["contradictions"]).all():
            out["contradictions"].append({"id": c.id,
                                          "a": (c.statement_a or "")[:250],
                                          "b": (c.statement_b or "")[:250],
                                          "reason": (c.reason or "")[:250],
                                          "pages": [c.page_a, c.page_b],
                                          "provenance": EXTRACTED})
    except Exception as e:
        log.warning("arena intel assembly failed: %s", e)
        warnings.append("Extracted intelligence could not be fully assembled.")
    if sel_claims and not out["claims"]:
        warnings.append("Selected claims did not match extracted claims; using unfiltered claims would broaden coverage.")
    return out


def _graph(db, case_id, warnings) -> dict:
    from app.db.models import GraphEdge, GraphNode, GraphVersion
    try:
        gv = (db.query(GraphVersion).filter_by(case_id=case_id)
              .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
              .order_by(GraphVersion.version_number.desc()).first())
        if not gv:
            warnings.append("No case graph snapshot available.")
            return {"nodes": [], "edges": [], "version": None}
        nodes = db.query(GraphNode).filter_by(version_id=gv.id).limit(CAPS["graph_nodes"]).all()
        edges = db.query(GraphEdge).filter_by(version_id=gv.id).limit(CAPS["graph_edges"]).all()
        by_id = {n.id: n for n in nodes}
        return {"version": gv.version_number, "status": gv.status,
                "nodes": [{"key": n.node_key, "type": n.node_type,
                           "label": (n.label or "")[:160],
                           "review": n.review_status,
                           "provenance": REVIEWED if n.review_status in ("ACCEPTED", "CORRECTED") else "case_graph"} for n in nodes],
                "edges": [{"type": e.edge_type,
                           "from": (by_id[e.source_node_id].label if e.source_node_id in by_id else e.source_node_id)[:120],
                           "to": (by_id[e.target_node_id].label if e.target_node_id in by_id else e.target_node_id)[:120],
                           "review": e.review_status,
                           "provenance": "case_graph"} for e in edges]}
    except Exception as e:
        log.warning("arena graph assembly failed: %s", e)
        warnings.append("Case graph could not be assembled.")
        return {"nodes": [], "edges": [], "version": None}


def _evidence(db, case_id, warnings) -> dict:
    from app.db.models import (EvidenceLink, EvidenceMapVersion,
                               ExtractedClaim, ExtractedEvent)
    try:
        mv = (db.query(EvidenceMapVersion).filter_by(case_id=case_id)
              .filter(EvidenceMapVersion.status.in_(("CURRENT", "STALE")))
              .order_by(EvidenceMapVersion.version_number.desc()).first())
        if not mv:
            warnings.append("No evidence map available; unsupported-claim analysis will be limited.")
            return {"links": [], "version": None}
        links = db.query(EvidenceLink).filter_by(version_id=mv.id).limit(CAPS["evidence_links"]).all()
        claim_titles = {c.id: c.title for c in db.query(ExtractedClaim).filter(
            ExtractedClaim.case_id == case_id).all()}
        out = []
        for link in links:
            out.append({"claim_id": link.claim_id,
                        "claim": (claim_titles.get(link.claim_id) or link.claim_id)[:160],
                        "relationship": link.relationship_type,
                        "evidence_ref": link.evidence_ref_id,
                        "document_id": link.document_id, "page": link.page_number,
                        "quote": (link.quote_text or "")[:250],
                        "review": link.review_status,
                        "origin": link.origin,
                        "provenance": REVIEWED if link.review_status in ("ACCEPTED", "CORRECTED") else "evidence_map"})
        _ = ExtractedEvent
        return {"version": mv.version_number, "status": mv.status, "links": out}
    except Exception as e:
        log.warning("arena evidence assembly failed: %s", e)
        warnings.append("Evidence map could not be assembled.")
        return {"links": [], "version": None}


def _timeline(db, case_id, warnings) -> dict:
    from app.db.models import (TimelineConflict, TimelineEntry,
                               TimelineVersion)
    try:
        tv = (db.query(TimelineVersion).filter_by(case_id=case_id)
              .filter(TimelineVersion.status.in_(("CURRENT", "STALE")))
              .order_by(TimelineVersion.version_number.desc()).first())
        if not tv:
            warnings.append("No timeline available.")
            return {"entries": [], "conflicts": [], "version": None}
        entries = db.query(TimelineEntry).filter_by(version_id=tv.id).limit(CAPS["timeline"]).all()
        conflicts = db.query(TimelineConflict).filter_by(version_id=tv.id).limit(10).all()
        return {"version": tv.version_number, "status": tv.status,
                "entries": [{"description": (e.description or "")[:220],
                             "date_as_written": e.date_as_written,
                             "normalized_date": getattr(e, "normalized_date", None),
                             "precision": getattr(e, "date_precision", "unknown"),
                             "provenance": "timeline"} for e in entries],
                "conflicts": [{"reason": (c.reason or "")[:250],
                               "statements": [str(s)[:200] for s in (c.statements or [])],
                               "review": c.review_status,
                               "provenance": "timeline"} for c in conflicts]}
    except Exception as e:
        log.warning("arena timeline assembly failed: %s", e)
        warnings.append("Timeline could not be assembled.")
        return {"entries": [], "conflicts": [], "version": None}


def _research(db, case_id, sel_auth, warnings) -> dict:
    from app.db.models import (CaseSavedAuthority, Judgment,
                               LegalResearchReport, Statute,
                               StatutoryProvision)
    out = {"reports": [], "authorities": []}
    try:
        reps = (db.query(LegalResearchReport).filter_by(case_id=case_id)
                .order_by(LegalResearchReport.created_at.desc()).limit(CAPS["reports"]).all())
        qtexts = {}
        if reps:
            from app.db.models import LegalResearchQuery
            for qrow in db.query(LegalResearchQuery).filter(
                    LegalResearchQuery.id.in_([r.query_id for r in reps])).all():
                qtexts[qrow.id] = qrow.question
        for r in reps:
            out["reports"].append({"id": r.id, "question": (qtexts.get(r.query_id) or "")[:300],
                                   "synthesis": (r.synthesis or "")[:800],
                                   "citations": (r.citations or [])[:8],
                                   "gaps": (r.gaps or [])[:6],
                                   "engine": r.engine,
                                   "provenance": "research"})
        q = db.query(CaseSavedAuthority).filter_by(case_id=case_id)
        if sel_auth:
            q = q.filter(CaseSavedAuthority.id.in_(sel_auth))
        for a in q.limit(CAPS["authorities"]).all():
            item = {"id": a.id, "kind": a.authority_kind,
                    "note": (a.note or "")[:200], "provenance": AUTHORITY}
            try:
                if a.authority_kind == "judgment":
                    j = db.get(Judgment, a.authority_id)
                    if j:
                        item.update({"title": j.case_title, "court": j.court,
                                     "citation": j.neutral_citation or j.reported_citation,
                                     "date": j.judgment_date})
                elif a.authority_kind == "statute":
                    s = db.get(Statute, a.authority_id)
                    if s:
                        item.update({"title": s.title, "year": s.year,
                                     "status": s.status})
                elif a.authority_kind == "provision":
                    p = db.get(StatutoryProvision, a.authority_id)
                    if p:
                        s = db.get(Statute, p.statute_id)
                        item.update({"title": f"{s.short_title or s.title} s.{p.section_number}" if s else p.section_number,
                                     "section": p.section_number,
                                     "text": (p.provision_text or "")[:400]})
            except Exception as e:
                log.warning("arena authority resolve failed: %s", e)
            out["authorities"].append(item)
        if not reps and not out["authorities"]:
            warnings.append("No legal research or saved authorities for this case; "
                            "authority-backed analysis will be limited.")
    except Exception as e:
        log.warning("arena research assembly failed: %s", e)
        warnings.append("Legal research could not be assembled.")
    return out


def _citations(db, case_id, warnings) -> dict:
    from app.db.models import CitationCheck, CitationDimensionResult
    out = []
    try:
        checks = (db.query(CitationCheck).filter_by(case_id=case_id)
                  .order_by(CitationCheck.updated_at.desc()).limit(CAPS["citation_checks"]).all())
        for c in checks:
            rows = db.query(CitationDimensionResult).filter_by(
                check_id=c.id, version_number=c.version_number).all()
            out.append({"id": c.id, "overall": c.overall_status,
                        "review": c.review_status,
                        "fixture_backed": c.fixture_backed,
                        "dimensions": {r.dimension: r.outcome for r in rows},
                        "proposition": (c.supplied_proposition or "")[:200],
                        "provenance": "citation_lab"})
        if not checks:
            warnings.append("No Citation Lab checks for this case; citation soundness is unverified.")
    except Exception as e:
        log.warning("arena citation assembly failed: %s", e)
        warnings.append("Citation checks could not be assembled.")
    return {"checks": out}


def _truncate(pkg: dict, budget: int) -> dict:
    """Shrink list sections proportionally until the package fits."""
    import copy
    pkg = copy.deepcopy(pkg)
    while len(json.dumps(pkg, default=str)) > budget:
        shrunk = False
        for section in ("intel", "graph", "evidence", "timeline", "research", "citations"):
            node = pkg.get(section)
            if isinstance(node, dict):
                for key, val in list(node.items()):
                    if isinstance(val, list) and len(val) > 2:
                        node[key] = val[: max(2, len(val) * 2 // 3)]
                        shrunk = True
            elif isinstance(node, list) and len(node) > 2:
                pkg[section] = node[: max(2, len(node) * 2 // 3)]
                shrunk = True
            if len(json.dumps(pkg, default=str)) <= budget:
                return pkg
        if not shrunk:
            for key in ("documents", "parties"):
                if isinstance(pkg.get(key), list) and len(pkg[key]) > 1:
                    pkg[key] = pkg[key][:1]
                    shrunk = True
            if not shrunk:
                break
    return pkg
