"""Phase 10 case snapshot assembler.

Every section carries source references (document, page, quote) and review /
epistemic labels verbatim from the originating module. Nothing is inferred
here: allegations stay allegations, AI suggestions stay suggestions, fixtures
stay labelled fixtures.
"""
from __future__ import annotations

import hashlib
import json
import logging

from app.reports.types import MAX_ITEMS_PER_SECTION

log = logging.getLogger(__name__)


def _iso(v) -> str | None:
    try:
        return v.isoformat() if v is not None else None
    except Exception:
        return None


def _stamp(v) -> str:
    """Fingerprint-grade timestamp: identical DB content must hash identically
    no matter which session computed it. SQLite returns naive datetimes on
    load while freshly-inserted rows may still carry tz-aware in-memory
    defaults — normalize both to naive UTC before hashing."""
    if v is None:
        return "-"
    try:
        from datetime import timezone
        if getattr(v, "tzinfo", None) is not None:
            v = v.astimezone(timezone.utc).replace(tzinfo=None)
        return v.isoformat()
    except Exception:
        return str(v)


def _cap(rows: list, limit: int = MAX_ITEMS_PER_SECTION) -> tuple[list, bool]:
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False


def _latest_run_ids(db, case_id: str) -> list[str]:
    from app.db.models import ExtractionRun
    return [r.id for r in db.query(ExtractionRun).filter_by(case_id=case_id)
            .order_by(ExtractionRun.created_at.desc()).limit(50).all()]


def _doc_names(db, case_id: str) -> dict[str, str]:
    from app.db.models import Document
    return {d.id: d.original_filename for d in
            db.query(Document).filter_by(case_id=case_id).all()}


def current_fingerprint(db, case_id: str) -> str:
    """Content fingerprint over everything a report draws on. Any new upload,
    extraction, review, mapping, research, citation or simulation changes it,
    which is exactly what marks older report versions stale."""
    from app.db.models import (ArenaReport, ArenaSimulation, Case,
                               CitationCheck, Document, EvidenceMapVersion,
                               ExtractionRun, GraphVersion, LegalResearchReport,
                               TimelineVersion)
    parts: list[str] = []
    tables = [
        (Document, Document.case_id), (ExtractionRun, ExtractionRun.case_id),
        (EvidenceMapVersion, EvidenceMapVersion.case_id),
        (TimelineVersion, TimelineVersion.case_id),
        (GraphVersion, GraphVersion.case_id),
        (LegalResearchReport, LegalResearchReport.case_id),
        (CitationCheck, CitationCheck.case_id),
        (ArenaSimulation, ArenaSimulation.case_id),
        (ArenaReport, None),
    ]
    for model, col in tables:
        try:
            q = db.query(model)
            if col is not None:
                q = q.filter(col == case_id)
            elif model is ArenaReport:
                sim_ids = [s.id for s in db.query(ArenaSimulation).filter_by(case_id=case_id).all()]
                q = q.filter(model.simulation_id.in_(sim_ids)) if sim_ids else q.filter(False)
            rows = q.all()
            stamps = sorted([_stamp(getattr(r, "updated_at", None)) for r in rows])
            parts.append(f"{model.__tablename__}:{len(rows)}:{stamps[-1] if stamps else '-'}")
        except Exception as e:
            log.warning("fingerprint skipped %s: %s", model.__tablename__, e)
            parts.append(f"{model.__tablename__}:?")
    try:
        case = db.get(Case, case_id)
        parts.append(f"case:{_stamp(case.updated_at) if case else '-'}")
    except Exception:
        parts.append("case:?")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def build_snapshot(db, case_id: str, config: dict) -> dict:
    """Assemble one bounded, provenance-labelled snapshot for the case."""
    from app.db.models import (ArenaFinding, ArenaReport, ArenaSimulation,
                               Case, CaseParty, CaseSavedAuthority, CitationCheck,
                               CitationDimensionResult, ContradictionCandidate,
                               Document, EvidenceLink, EvidenceMapVersion,
                               EvidenceReference, ExtractedClaim,
                               ExtractedEntity, ExtractedEvent, ExtractedFact,
                               FinancialRecord, GraphEdge, GraphNode,
                               GraphVersion, Judgment, LegalReference,
                               LegalResearchQuery, LegalResearchReport,
                               Statute, StatutoryProvision, TimelineConflict,
                               TimelineEntry, TimelineVersion)
    cfg_docs = set(config.get("document_ids") or [])
    cfg_claims = set(config.get("claim_ids") or [])
    cfg_reports = set(config.get("research_report_ids") or [])
    cfg_checks = set(config.get("citation_check_ids") or [])
    cfg_sims = set(config.get("simulation_ids") or [])
    include_unreviewed = bool(config.get("include_unreviewed", False))
    detail = config.get("source_detail", "standard")
    date_from = config.get("timeline_from") or ""
    date_too = config.get("timeline_to") or ""

    def _reviewed_only(rows: list, get_status):
        if include_unreviewed:
            return rows, False
        kept = [r for r in rows if get_status(r) in ("ACCEPTED", "CORRECTED")]
        return kept, len(kept) != len(rows)

    snap: dict = {"warnings": [], "excluded_unreviewed": False}
    names = _doc_names(db, case_id)
    run_ids = _latest_run_ids(db, case_id)

    case = db.get(Case, case_id)
    snap["case"] = {
        "id": case.id, "title": case.title, "case_number": case.case_number,
        "case_type": case.case_type, "status": case.status,
        "jurisdiction": case.jurisdiction, "court": case.court,
        "description": case.description or "",
        "created_at": _iso(case.created_at), "updated_at": _iso(case.updated_at),
        "provenance": "case record",
    }
    snap["parties"] = [
        {"id": p.id, "name": p.name, "party_type": p.party_type,
         "contact": p.contact or "", "notes": p.notes or "",
         "provenance": "case record"}
        for p in db.query(CaseParty).filter_by(case_id=case_id).all()]
    snap["parties"], _ = _cap(snap["parties"])

    docs = db.query(Document).filter_by(case_id=case_id).order_by(Document.created_at).all()
    if cfg_docs:
        docs = [d for d in docs if d.id in cfg_docs]
    snap["documents"] = [{
        "id": d.id, "filename": d.original_filename, "category": d.document_category,
        "mime": d.mime_type, "size": d.file_size, "pages": d.page_count,
        "status": d.processing_status, "error": d.processing_error or "",
        "checksum": d.sha256_checksum, "processed_at": _iso(d.processed_at),
        "provenance": "uploaded document"} for d in docs]
    snap["documents"], docs_truncated = _cap(snap["documents"])
    if docs_truncated:
        snap["warnings"].append("Document inventory truncated to 200 rows; select documents to narrow.")

    def _intel(model, fmt):
        rows = db.query(model).filter_by(case_id=case_id)
        if run_ids:
            rows = rows.filter(model.extraction_run_id.in_(run_ids))
        rows = rows.order_by(model.created_at).all()
        if cfg_docs and hasattr(model, "document_id"):
            rows = [r for r in rows if r.document_id in cfg_docs]
        return rows

    facts = _intel(ExtractedFact, None)
    facts, facts_excl = _reviewed_only(facts, lambda r: r.review_status)
    snap["excluded_unreviewed"] = snap["excluded_unreviewed"] or facts_excl
    snap["facts"] = [{
        "id": f.id, "text": f.statement_text, "category": f.fact_category,
        "epistemic": f.epistemic, "attributed_to": f.attributed_to or "",
        "document": names.get(f.document_id, ""), "document_id": f.document_id,
        "page": f.page_number, "quote": f.quote_text or "",
        "review": f.review_status, "reviewer_note": f.reviewer_note or "",
        "corrected_text": f.corrected_text or "",
        "provenance": "human-reviewed extraction" if f.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for f in facts]
    snap["facts"], t = _cap(snap["facts"])
    if t:
        snap["warnings"].append("Facts truncated to 200 rows.")

    claims = _intel(ExtractedClaim, None)
    if cfg_claims:
        claims = [c for c in claims if c.id in cfg_claims]
    claims, claims_excl = _reviewed_only(claims, lambda r: r.review_status)
    snap["excluded_unreviewed"] = snap["excluded_unreviewed"] or claims_excl
    snap["claims"] = [{
        "id": c.id, "title": c.title, "description": c.description,
        "claimant": c.claimant or "", "opposing": c.opposing_party or "",
        "kind": c.claim_kind, "relief": c.relief_requested or "",
        "document": names.get(c.document_id, ""), "document_id": c.document_id,
        "page": c.page_number, "quote": c.quote_text or "",
        "supporting_quotes": list(c.supporting_quotes or []),
        "review": c.review_status, "reviewer_note": c.reviewer_note or "",
        "corrected_text": c.corrected_text or "",
        "provenance": "human-reviewed extraction" if c.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for c in claims]
    snap["claims"], t = _cap(snap["claims"])
    if t:
        snap["warnings"].append("Claims truncated to 200 rows.")

    snap["events"] = [{
        "id": e.id, "description": e.description, "category": e.event_category,
        "document": names.get(e.document_id, ""), "document_id": e.document_id,
        "page": e.page_number, "review": e.review_status,
        "provenance": "human-reviewed extraction" if e.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for e in _intel(ExtractedEvent, None)]
    snap["entities"] = [{
        "id": n.id, "name": n.name_as_written, "category": n.category,
        "document": names.get(n.document_id, ""), "document_id": n.document_id,
        "review": n.review_status,
        "provenance": "human-reviewed extraction" if n.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for n in _intel(ExtractedEntity, None)]
    snap["legal_refs"] = [{
        "id": r.id, "act": r.act_name, "provision": r.provision,
        "case_name": r.case_name, "citation": r.citation_string,
        "exact_text": r.exact_text or "",
        "document": names.get(r.document_id, ""), "document_id": r.document_id,
        "page": r.page_number, "review": r.review_status,
        "provenance": "extracted reference (unreviewed)" if r.review_status not in ("ACCEPTED", "CORRECTED") else "human-reviewed extraction"} for r in _intel(LegalReference, None)]
    snap["evidence_items"] = [{
        "id": r.id, "description": r.description, "type": r.evidence_type,
        "exhibit": r.exhibit_ref or "", "party": r.related_party or "",
        "presence": r.evidence_presence,
        "document": names.get(r.document_id, ""), "document_id": r.document_id,
        "page": r.page_number, "quote": r.quote_text or "",
        "review": r.review_status,
        "provenance": "human-reviewed extraction" if r.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for r in _intel(EvidenceReference, None)]
    snap["financials"] = [{
        "id": r.id, "amount": r.amount_text, "value": r.amount_value,
        "currency": r.currency, "category": r.fin_category,
        "payer": r.payer or "", "payee": r.payee or "",
        "document": names.get(r.document_id, ""), "document_id": r.document_id,
        "page": r.page_number, "review": r.review_status,
        "provenance": "human-reviewed extraction" if r.review_status in ("ACCEPTED", "CORRECTED") else "extracted intelligence (unreviewed)"} for r in _intel(FinancialRecord, None)]
    snap["contradictions"] = [{
        "id": c.id, "statement_a": c.statement_a, "statement_b": c.statement_b,
        "document_a": names.get(c.document_a_id, ""), "page_a": c.page_a,
        "document_b": names.get(c.document_b_id, ""), "page_b": c.page_b,
        "reason": c.reason or "", "review": c.review_status,
        "provenance": "candidate contradiction (requires review)"} for c in _intel(ContradictionCandidate, None)]

    mv = (db.query(EvidenceMapVersion).filter_by(case_id=case_id)
          .filter(EvidenceMapVersion.status.in_(("CURRENT", "STALE")))
          .order_by(EvidenceMapVersion.version_number.desc()).first())
    links = db.query(EvidenceLink).filter_by(version_id=mv.id).all() if mv else []
    if cfg_claims:
        links = [ln for ln in links if ln.claim_id in cfg_claims]
    claim_titles = {c.id: c.title for c in db.query(ExtractedClaim).filter_by(case_id=case_id).all()}
    snap["evidence_map"] = {
        "version": mv.version_number if mv else None,
        "status": mv.status if mv else "missing",
        "links": [{
            "claim": claim_titles.get(ln.claim_id, ln.claim_id), "claim_id": ln.claim_id,
            "relationship": ln.relationship_type, "origin": ln.origin,
            "confidence": ln.confidence, "review": ln.review_status,
            "reviewer_note": ln.reviewer_note or "",
            "document": names.get(ln.document_id or "", ""), "document_id": ln.document_id,
            "page": ln.page_number, "quote": (ln.quote_text or "")[:500],
            "provenance": "human decision" if ln.review_status in ("ACCEPTED", "CORRECTED") else "evidence map (unreviewed)"} for ln in links],
    }
    if not include_unreviewed:
        before = len(snap["evidence_map"]["links"])
        snap["evidence_map"]["links"] = [ln for ln in snap["evidence_map"]["links"]
                                         if ln["review"] in ("ACCEPTED", "CORRECTED")]
        if len(snap["evidence_map"]["links"]) != before:
            snap["excluded_unreviewed"] = True

    tv = (db.query(TimelineVersion).filter_by(case_id=case_id)
          .filter(TimelineVersion.status.in_(("CURRENT", "STALE")))
          .order_by(TimelineVersion.version_number.desc()).first())
    entries = db.query(TimelineEntry).filter_by(version_id=tv.id).order_by(TimelineEntry.sort_key).all() if tv else []
    if date_from:
        entries = [e for e in entries if (e.normalized_date or "") >= date_from]
    if date_too:
        entries = [e for e in entries if (e.normalized_date or "") <= date_too]
    snap["timeline"] = {
        "version": tv.version_number if tv else None,
        "status": tv.status if tv else "missing",
        "entries": [{
            "description": e.description, "date_as_written": e.date_as_written,
            "normalized_date": e.normalized_date, "precision": e.date_precision,
            "date_status": e.date_status, "category": e.event_category,
            "document": names.get(e.document_id or "", ""), "document_id": e.document_id,
            "page": e.page_number, "quote": (e.quote_text or "")[:400],
            "review": e.review_status,
            "provenance": "human-reviewed timeline" if e.review_status in ("ACCEPTED", "CORRECTED") else "timeline (unreviewed)"} for e in entries],
        "conflicts": [{
            "reason": c.reason or "", "statements": list(c.statements or []),
            "review": c.review_status,
            "provenance": "timeline conflict flag (requires review)"} for c in
            (db.query(TimelineConflict).filter_by(version_id=tv.id).all() if tv else [])],
    }

    gv = (db.query(GraphVersion).filter_by(case_id=case_id)
          .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
          .order_by(GraphVersion.version_number.desc()).first())
    nodes = db.query(GraphNode).filter_by(version_id=gv.id).all() if gv else []
    edges = db.query(GraphEdge).filter_by(version_id=gv.id).all() if gv else []
    by_id = {n.id: n for n in nodes}
    snap["graph"] = {
        "version": gv.version_number if gv else None,
        "status": gv.status if gv else "missing",
        "node_count": len(nodes), "edge_count": len(edges),
        "nodes": [{"label": n.label, "type": n.node_type,
                   "review": n.review_status,
                   "provenance": "human-reviewed graph" if n.review_status in ("ACCEPTED", "CORRECTED") else "case graph (unreviewed)"} for n in nodes[:100]],
        "edges": [{"type": e.edge_type,
                   "from": (by_id[e.source_node_id].label if e.source_node_id in by_id else e.source_node_id)[:120],
                   "to": (by_id[e.target_node_id].label if e.target_node_id in by_id else e.target_node_id)[:120],
                   "review": e.review_status} for e in edges[:200]],
    }

    reps = db.query(LegalResearchReport).filter_by(case_id=case_id).order_by(LegalResearchReport.research_timestamp.desc()).all()
    if cfg_reports:
        reps = [r for r in reps if r.id in cfg_reports]
    qtexts = {}
    if reps:
        for qrow in db.query(LegalResearchQuery).filter(
                LegalResearchQuery.id.in_([r.query_id for r in reps])).all():
            qtexts[qrow.id] = qrow.question
    snap["research"] = [{
        "id": r.id, "question": qtexts.get(r.query_id, ""),
        "synthesis": r.synthesis or "", "engine": r.engine,
        "citations": list(r.citations or [])[:20],
        "statutes_used": list(r.statutes_used or [])[:20],
        "limitations": list(r.limitations or []), "gaps": list(r.gaps or []),
        "at": _iso(r.research_timestamp),
        "provenance": "legal research (external authorities, not case evidence)"} for r in reps[:25]]
    saved = db.query(CaseSavedAuthority).filter_by(case_id=case_id).all()
    resolved_saved = []
    for a in saved:
        item = {"id": a.id, "kind": a.authority_kind, "note": a.note or "",
                "provenance": "saved external authority"}
        try:
            if a.authority_kind == "judgment":
                j = db.get(Judgment, a.authority_id)
                if j:
                    item.update({"title": j.case_title, "court": j.court,
                                 "citation": j.neutral_citation or j.reported_citation,
                                 "date": j.judgment_date, "is_fixture": j.is_fixture,
                                 "source_url": j.source_url})
            elif a.authority_kind == "statute":
                s = db.get(Statute, a.authority_id)
                if s:
                    item.update({"title": s.title, "year": s.year, "status": s.status,
                                 "is_fixture": s.is_fixture})
            elif a.authority_kind == "provision":
                p = db.get(StatutoryProvision, a.authority_id)
                if p:
                    s = db.get(Statute, p.statute_id)
                    item.update({"title": f"{s.short_title or s.title} s.{p.section_number}" if s else p.section_number,
                                 "section": p.section_number,
                                 "text": (p.provision_text or "")[:400],
                                 "effective_from": p.effective_from,
                                 "effective_to": p.effective_to,
                                 "is_fixture": p.is_fixture})
        except Exception as e:
            log.warning("saved authority resolve failed: %s", e)
        resolved_saved.append(item)
    snap["saved_authorities"] = resolved_saved

    checks = db.query(CitationCheck).filter_by(case_id=case_id).order_by(CitationCheck.updated_at.desc()).all()
    if cfg_checks:
        checks = [c for c in checks if c.id in cfg_checks]
    check_rows = []
    for c in checks[:50]:
        rows = db.query(CitationDimensionResult).filter_by(
            check_id=c.id, version_number=c.version_number).all()
        check_rows.append({
            "id": c.id, "submitted": c.submitted_text or "",
            "proposition": c.supplied_proposition or "",
            "quotation": c.supplied_quotation or "",
            "overall": c.overall_status, "review": c.review_status,
            "fixture_backed": c.fixture_backed,
            "dimensions": {r.dimension: {"outcome": r.outcome,
                                         "explanation": r.explanation or "",
                                         "method": r.method or ""}
                           for r in rows},
            "provenance": "citation lab (fixture-backed)" if c.fixture_backed else "citation lab"})
    snap["citations"] = check_rows

    sims = db.query(ArenaSimulation).filter_by(case_id=case_id).order_by(ArenaSimulation.updated_at.desc()).all()
    if cfg_sims:
        sims = [s for s in sims if s.id in cfg_sims]
    sim_rows = []
    for s in sims[:20]:
        from app.db.models import ArenaMessage
        findings = db.query(ArenaFinding).filter_by(simulation_id=s.id).all()
        msgs = db.query(ArenaMessage).filter_by(simulation_id=s.id).order_by(ArenaMessage.turn_number).all()
        rep = (db.query(ArenaReport).filter_by(simulation_id=s.id)
               .order_by(ArenaReport.version_number.desc()).first())
        sim_rows.append({
            "id": s.id, "title": s.title or "", "sim_type": s.sim_type,
            "status": s.status, "issues": list(s.issues or []),
            "findings": [{
                "agent": f.agent_role, "category": f.category,
                "title": f.title, "detail": f.detail,
                "hypothetical": f.hypothetical,
                "verification": f.verification_status,
                "provenance": "simulated hypothetical" if f.hypothetical else "simulation finding (source-grounded)"} for f in findings[:60]],
            "messages": [{"role": m.role, "text": (m.text or "")[:600]} for m in msgs[:60]],
            "report_sections": dict(rep.sections or {}) if rep else {},
            "disclaimer": "Simulation — not a judicial outcome.",
            "provenance": "courtroom simulation (preparation aid)"})
    snap["simulations"] = sim_rows

    snap["fingerprint"] = current_fingerprint(db, case_id)
    snap["generated_detail"] = detail
    blob = json.dumps(snap, default=str)
    from app.reports.types import MAX_SNAPSHOT_BYTES
    if len(blob.encode()) > MAX_SNAPSHOT_BYTES:
        snap["warnings"].append("Snapshot exceeded the size budget; lists were already capped at 200 rows per section.")
    return snap


def preview_outline(config: dict, snapshot: dict) -> dict:
    """Report preview: section hierarchy, item counts, warnings — no files."""
    from app.reports.types import SECTION_LABELS
    counts = {
        "case_overview": 1, "parties": len(snapshot.get("parties", [])),
        "case_background": 1,
        "document_inventory": len(snapshot.get("documents", [])),
        "executive_summary": 1,
        "extracted_facts": len(snapshot.get("facts", [])),
        "claims": len(snapshot.get("claims", [])),
        "issues": len(snapshot.get("simulations", [])[0].get("report_sections", {}).get("unresolved_questions", []) or []) if snapshot.get("simulations") else 0,
        "evidence_inventory": len(snapshot.get("evidence_items", [])),
        "claim_evidence_mapping": len(snapshot.get("evidence_map", {}).get("links", [])),
        "contradictions": len(snapshot.get("contradictions", [])),
        "timeline": len(snapshot.get("timeline", {}).get("entries", [])),
        "graph_summary": snapshot.get("graph", {}).get("node_count", 0),
        "statutes": len(snapshot.get("saved_authorities", [])),
        "judgments": len(snapshot.get("saved_authorities", [])),
        "research_findings": len(snapshot.get("research", [])),
        "citation_verification": len(snapshot.get("citations", [])),
        "arena_findings": sum(len(s.get("findings", [])) for s in snapshot.get("simulations", [])),
        "evidence_gaps": 1, "unresolved_questions": 1, "further_preparation": 1,
        "source_index": 1, "limitations": 1,
    }
    return {
        "sections": [{"key": k, "label": SECTION_LABELS[k],
                      "items": counts.get(k, 0)} for k in config.get("sections", [])],
        "warnings": list(snapshot.get("warnings", [])),
        "excluded_unreviewed": bool(snapshot.get("excluded_unreviewed", False)),
        "include_unreviewed": bool(config.get("include_unreviewed", False)),
        "fingerprint": snapshot.get("fingerprint", ""),
    }
