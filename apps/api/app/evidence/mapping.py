"""Deterministic evidence-to-claim mapping over Phase 3 intelligence.

Honesty rules (extend Phases 3/5 to claim↔evidence relations):
- A mention is not support: same-document co-occurrence alone never yields
  SUPPORTS/CHALLENGES, only CONTEXTUAL candidates clearly marked AI_SUGGESTED.
- Amounts are never upgraded: a financial record matching a claimed amount is
  CONTEXTUAL with an explicit warning (payment may satisfy rather than support).
- Denials never auto-contradict: CHALLENGES candidates require a denial/admission
  fact bridge plus textual overlap, and stay PENDING_REVIEW suggestions.
- Original intel rows are never rewritten; human review lives in overrides +
  manual links and is re-applied on every regeneration.
- No LLM is used; generation works with the provider absent.
"""
import re
from datetime import UTC, datetime

from app.db.models import (
    ContradictionCandidate,
    Document,
    EvidenceLink,
    EvidenceLinkOverride,
    EvidenceManualLink,
    EvidenceMapVersion,
    EvidenceReference,
    ExtractedClaim,
    ExtractedFact,
    ExtractionRun,
    FinancialRecord,
)
from app.evidence.schemas import coverage_for

MAX_LINKS = 800
STOP = {"that", "this", "with", "from", "have", "been", "were", "said", "will",
        "shall", "upon", "which", "their", "plaintiff", "defendant"}


def _now():
    return datetime.now(UTC)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", _norm(text)) if w not in STOP}


def _overlap(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta), len(tb))


def _latest_run_ids(db, case_id: str) -> list[str]:
    runs = db.query(ExtractionRun).filter_by(case_id=case_id).order_by(ExtractionRun.created_at.desc()).all()
    seen: set[str] = set()
    ids: list[str] = []
    for r in runs:
        if r.document_id not in seen and r.status in ("COMPLETED", "PARTIAL"):
            seen.add(r.document_id)
            ids.append(r.id)
    return ids


def broker_up() -> bool:
    import socket
    from urllib.parse import urlparse

    from app.core.config import get_settings
    try:
        u = urlparse(get_settings().redis_url)
        s = socket.create_connection((u.hostname or "localhost", u.port or 6379), timeout=0.5)
        s.close()
        return True
    except Exception:
        return False


def mark_evidence_stale(db, case_id: str) -> None:
    cur = db.query(EvidenceMapVersion).filter_by(case_id=case_id, status="CURRENT").first()
    if cur is not None:
        cur.status = "STALE"
        db.commit()


def compute_evidence_stale(db, case_id: str, version: EvidenceMapVersion) -> bool:
    if version.status in ("GENERATING", "FAILED"):
        return False
    if version.status == "STALE":
        return True
    if set(version.run_ids or []) != set(_latest_run_ids(db, case_id)):
        return True
    created = version.created_at
    if created is None:
        return True
    from app.db.models import Document as _Doc
    if db.query(_Doc).filter(_Doc.case_id == case_id, _Doc.processed_at.is_not(None),
                             _Doc.processed_at > created).first() is not None:
        return True
    for model in (ExtractedClaim, EvidenceReference, FinancialRecord, ExtractedFact,
                  ContradictionCandidate, EvidenceManualLink):
        # Note: events are timeline inputs, not evidence inputs (related_* links
        # derive from claim/evidence text), so event reviews stale the timeline only.
        if db.query(model.id).filter(model.case_id == case_id, model.updated_at > created).first() is not None:
            return True
    return False


def _claim_text(c: ExtractedClaim) -> str:
    return " ".join([c.title or "", c.description or "", c.relief_requested or "",
                     " ".join(c.supporting_quotes or [])])


def _ev_candidates(db, run_ids: list[str]) -> list[dict]:
    """Unified evidence candidates: extracted references + financial records."""
    out = []
    for e in db.query(EvidenceReference).filter(EvidenceReference.extraction_run_id.in_(run_ids)).all():
        out.append({"kind": "evidence", "id": e.id, "type": e.evidence_type or "other",
                    "label": (e.exhibit_ref or e.description or "Evidence reference")[:200],
                    "description": e.description or "", "exhibit_ref": e.exhibit_ref or "",
                    "related_party": e.related_party or "", "presence": e.evidence_presence or "unclear",
                    "document_id": e.document_id, "page_number": e.page_number,
                    "quote": e.quote_text or e.description or "", "run_id": e.extraction_run_id,
                    "confidence": float(e.confidence or 0.5)})
    for f in db.query(FinancialRecord).filter(FinancialRecord.extraction_run_id.in_(run_ids)).all():
        out.append({"kind": "financial", "id": f.id, "type": f.fin_category or "other",
                    "label": (f.amount_text or "Financial record")[:200],
                    "description": f.quote_text or f.amount_text or "",
                    "exhibit_ref": "", "related_party": " ".join(p for p in [f.payer, f.payee] if p),
                    "presence": "mentioned", "document_id": f.document_id,
                    "page_number": f.page_number, "quote": f.quote_text or f.amount_text or "",
                    "run_id": f.extraction_run_id, "confidence": float(f.confidence or 0.5),
                    "payment_status": f.payment_status or "unknown",
                    "amount_text": f.amount_text or ""})
    return out


def _graph_keys(db, case_id: str, claim_ids: set[str], ev_ids: set[str]) -> tuple[dict, dict]:
    """Stable Phase 5 node keys for integration. Best-effort: empty when no CURRENT graph."""
    from app.db.models import GraphNode, GraphVersion
    gv = (db.query(GraphVersion).filter_by(case_id=case_id)
          .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
          .order_by(GraphVersion.version_number.desc()).first())
    if gv is None:
        return {}, {}
    ck, ek = {}, {}
    for n in db.query(GraphNode).filter_by(version_id=gv.id).filter(
            GraphNode.node_type == "CLAIM").all():
        if n.source_id in claim_ids:
            ck[n.source_id] = n.node_key
    for n in db.query(GraphNode).filter_by(version_id=gv.id).filter(
            GraphNode.node_type.in_(("EVIDENCE", "FINANCIAL_RECORD"))).all():
        if n.source_id in ev_ids:
            ek[n.source_id] = n.node_key
    return ck, ek


def _overrides(db, case_id: str) -> dict[str, EvidenceLinkOverride]:
    return {o.link_key: o for o in db.query(EvidenceLinkOverride).filter_by(case_id=case_id).all()}


def link_key_for(rel: str, claim_id: str, kind: str, ev_id: str) -> str:
    return f"{rel}:claim:{claim_id}=>{kind}:{ev_id}"


def build_evidence_map(case_id: str, db, requested_by: str | None = None, reason: str = "") -> dict:
    """Idempotent deterministic regeneration. Failure preserves the last snapshot."""
    from app.db.models import Case
    case = db.get(Case, case_id)
    if not case:
        return {"status": "missing"}
    org_id = case.organization_id
    run_ids = _latest_run_ids(db, case_id)
    if not run_ids:
        raise ValueError("No completed extractions for this case yet.")

    prev = db.query(EvidenceMapVersion).filter(
        EvidenceMapVersion.case_id == case_id,
        EvidenceMapVersion.status.in_(("CURRENT", "STALE"))).order_by(
        EvidenceMapVersion.version_number.desc()).first()
    next_no = (db.query(EvidenceMapVersion).filter_by(case_id=case_id).count() or 0) + 1
    if prev is not None and prev.status == "CURRENT" \
            and set(prev.run_ids or []) == set(run_ids) \
            and not compute_evidence_stale(db, case_id, prev):
        return {"status": "CURRENT", "version_id": prev.id,
                "version_number": prev.version_number, "reused": True,
                "claims": prev.claim_count, "links": prev.link_count}

    version = EvidenceMapVersion(organization_id=org_id, case_id=case_id, version_number=next_no,
                                 status="GENERATING", run_ids=run_ids, document_ids=[],
                                 created_by=requested_by)
    db.add(version)
    db.flush()
    try:
        docs = db.query(Document).filter_by(case_id=case_id).all()
        doc_by_id = {d.id: d for d in docs}
        version.document_ids = [d.id for d in docs]
        claims = db.query(ExtractedClaim).filter(ExtractedClaim.extraction_run_id.in_(run_ids)).all()
        facts = db.query(ExtractedFact).filter(ExtractedFact.extraction_run_id.in_(run_ids)).all()
        evs = _ev_candidates(db, run_ids)
        claim_ids = {c.id for c in claims}
        ev_id_set = {e["id"] for e in evs}
        claim_node, ev_node = _graph_keys(db, case_id, claim_ids, ev_id_set)

        links: dict[str, dict] = {}

        def add(rel: str, claim, ev: dict, origin: str, conf: float, quote: str, reason_: str,
                extra_prov: dict | None = None) -> None:
            if len(links) >= MAX_LINKS:
                return
            key = link_key_for(rel, claim.id, ev["kind"], ev["id"])
            if key in links:
                return
            prov = {"claim_id": claim.id, "claim_title": (claim.title or "")[:300],
                    "claim_kind": claim.claim_kind or "",
                    "evidence_kind": ev["kind"], "evidence_ref_id": ev["id"],
                    "evidence_type": ev["type"], "exhibit_ref": ev.get("exhibit_ref", ""),
                    "evidence_presence": ev.get("presence", "unclear"),
                    "extraction_run_id": ev["run_id"], "reason": reason_}
            if extra_prov:
                prov.update(extra_prov)
            links[key] = {"link_key": key, "claim_id": claim.id, "evidence_ref_id": ev["id"],
                          "relationship_type": rel, "direction": "EVIDENCE_TO_CLAIM",
                          "origin": origin, "confidence": max(0.0, min(1.0, float(conf or 0.5))),
                          "document_id": ev["document_id"], "page_number": ev["page_number"],
                          "quote_text": (quote or "")[:2000], "provenance": prov,
                          "claim_node_key": claim_node.get(claim.id, ""),
                          "evidence_node_key": ev_node.get(ev["id"], "")}

        denials = [f for f in facts if f.epistemic == "DENIAL"]
        admissions = [f for f in facts if f.epistemic == "ADMISSION"]

        for c in claims:
            ctext = _claim_text(c)
            for ev in evs:
                desc = ev["description"] or ""
                # E1: claim passage cites the exhibit marker -> explicit support.
                if ev.get("exhibit_ref") and _norm(ev["exhibit_ref"]) in _norm(ctext):
                    hit = next((q for q in (c.supporting_quotes or []) + [c.description or "", c.relief_requested or ""]
                                if _norm(ev["exhibit_ref"]) in _norm(q)), ev["quote"])
                    add("SUPPORTS", c, ev, "EXPLICIT", 0.85, hit,
                        f"Claim text cites {ev['exhibit_ref']} directly.")
                    continue
                # E2: verbatim containment either way -> explicit support.
                # Guard: never link a claim to its own sentence. The extractor
                # sometimes records the claim sentence itself as an evidence
                # reference; treating that as support would be circular.
                own = _norm((c.description or "") + " " + (c.relief_requested or ""))
                nd, nc = _norm(desc), _norm(ctext)
                if _overlap(desc, own) >= 0.85:
                    continue
                if len(nd) >= 40 and (nd in nc or nc in nd and len(nc) >= 40):
                    add("SUPPORTS", c, ev, "EXPLICIT", 0.8, ev["quote"],
                        "Evidence passage appears verbatim in the claim text (or vice versa).")
                    continue
                # E3: related party matches a claim party -> explicit context.
                rp = _norm(ev.get("related_party", ""))
                parties = [p for p in [_norm(c.claimant or ""), _norm(c.opposing_party or "")] if len(p) > 2]
                if rp and any(rp in p or p in rp for p in parties):
                    add("CONTEXTUAL", c, ev, "EXPLICIT", 0.6, ev["quote"],
                        "Evidence names a party to this claim; relevance needs human judgment.")
                    continue
                # E4: same amount in relief sought -> contextual with warning.
                if ev["kind"] == "financial" and ev.get("amount_text") \
                        and _norm(ev["amount_text"]) in _norm(c.relief_requested or ""):
                    add("CONTEXTUAL", c, ev, "EXPLICIT", 0.6, ev["quote"],
                        "Same amount appears in relief sought and a financial record. "
                        "A recorded payment may satisfy rather than support the claim — "
                        "direction requires human judgment.",
                        {"payment_status": ev.get("payment_status", "unknown"),
                         "warning": "Amounts never auto-support or auto-defeat a claim."})
                    continue
                # S4/S3: admission/denial fact bridges, same document only.
                bridged = False
                for f in admissions:
                    if f.document_id == ev["document_id"] and _overlap(f.statement_text, ctext) >= 0.4 \
                            and _overlap(desc, f.statement_text) >= 0.35:
                        add("SUPPORTS", c, ev, "AI_SUGGESTED", 0.5, ev["quote"],
                            "An admission overlapping this claim appears alongside this evidence. "
                            "Candidate only — requires human review.",
                            {"bridge_fact_id": f.id, "bridge_statement": f.statement_text[:500]})
                        bridged = True
                        break
                if bridged:
                    continue
                for f in denials:
                    if f.document_id == ev["document_id"] and _overlap(f.statement_text, ctext) >= 0.4 \
                            and _overlap(desc, f.statement_text) >= 0.35:
                        add("CHALLENGES", c, ev, "AI_SUGGESTED", 0.5, ev["quote"],
                            "A denial overlapping this claim appears alongside this evidence. "
                            "Candidate only — requires human review; a denial is not a contradiction.",
                            {"bridge_fact_id": f.id, "bridge_statement": f.statement_text[:500],
                             "warning": "Denials describe a party's position, not falsity."})
                        bridged = True
                        break
                if bridged:
                    continue
                # S1/S2: textual overlap candidates, clearly marked.
                ov = _overlap(desc, ctext)
                threshold = 0.35 if ev["document_id"] == c.document_id else 0.45
                if ov >= threshold and len(_tokens(desc)) >= 3:
                    add("CONTEXTUAL", c, ev, "AI_SUGGESTED", round(min(0.55, ov), 2), ev["quote"],
                        "Textual overlap candidate (" +
                        ("same document" if ev["document_id"] == c.document_id else "cross-document") +
                        "). Candidate only — requires human review.",
                        {"overlap": round(ov, 3)})
                    continue
                # Otherwise: no supportable relationship. The absence of a link
                # is itself the signal (claim may have no identified evidence).

        # Manual human links merge into every snapshot as HUMAN origin.
        for m in db.query(EvidenceManualLink).filter_by(case_id=case_id, status="ACTIVE").all():
            claim = next((c for c in claims if c.id == m.claim_id), None)
            ev = next((e for e in evs if e["id"] == m.evidence_ref_id), None)
            if claim is None or ev is None:
                continue  # stale manual ref: source intel superseded; never fabricate
            key = link_key_for(m.relationship_type, claim.id, ev["kind"], ev["id"])
            if key in links:
                continue
            links[key] = {"link_key": key, "claim_id": claim.id, "evidence_ref_id": ev["id"],
                          "relationship_type": m.relationship_type, "direction": "EVIDENCE_TO_CLAIM",
                          "origin": "HUMAN", "confidence": 1.0,
                          "document_id": ev["document_id"], "page_number": ev["page_number"],
                          "quote_text": (ev["quote"] or "")[:2000],
                          "provenance": {"claim_id": claim.id, "claim_title": (claim.title or "")[:300],
                                         "evidence_kind": ev["kind"], "evidence_ref_id": ev["id"],
                                         "evidence_type": ev["type"],
                                         "reason": "Human-identified relationship.",
                                         "manual_link_id": m.id,
                                         "reviewer_note": m.reviewer_note},
                          "claim_node_key": claim_node.get(claim.id, ""),
                          "evidence_node_key": ev_node.get(ev["id"], "")}

        if not claims:
            raise ValueError("No extracted claims for this case yet.")

        # Persist snapshot + apply surviving human overrides.
        ovr = _overrides(db, case_id)
        for key, lnk in links.items():
            row = EvidenceLink(version_id=version.id, organization_id=org_id, case_id=case_id,
                               link_key=key, claim_id=lnk["claim_id"],
                               evidence_ref_id=lnk["evidence_ref_id"],
                               relationship_type=lnk["relationship_type"],
                               direction=lnk["direction"], origin=lnk["origin"],
                               confidence=lnk["confidence"],
                               document_id=lnk["document_id"] if lnk["document_id"] in doc_by_id else None,
                               page_number=lnk["page_number"], quote_text=lnk["quote_text"],
                               provenance=lnk["provenance"],
                               claim_node_key=lnk["claim_node_key"],
                               evidence_node_key=lnk["evidence_node_key"])
            o = ovr.get(key)
            if o is not None:
                row.review_status = o.review_status
                row.reviewer_note = o.reviewer_note or row.reviewer_note
                row.reviewed_by = o.reviewed_by
                row.reviewed_at = o.updated_at
                if o.relationship_type:
                    row.relationship_type = o.relationship_type
            db.add(row)
            db.flush()
        db.flush()
        # Coverage is computed from persisted rows (overrides applied).
        rows = db.query(EvidenceLink).filter_by(version_id=version.id).all()
        by_claim: dict[str, list] = {}
        for r in rows:
            by_claim.setdefault(r.claim_id, []).append(
                {"relationship_type": r.relationship_type, "origin": r.origin,
                 "review_status": r.review_status})
        per_claim = {cid: coverage_for(items) for cid, items in by_claim.items()}
        for c in claims:
            per_claim.setdefault(c.id, "no_evidence")
        version.claim_count = len(claims)
        version.link_count = len(rows)
        version.stats = {"claims": len(claims), "links": len(rows),
                         "explicit": sum(1 for r in rows if r.origin == "EXPLICIT"),
                         "suggested": sum(1 for r in rows if r.origin == "AI_SUGGESTED"),
                         "human": sum(1 for r in rows if r.origin == "HUMAN"),
                         "coverage": {k: sum(1 for v in per_claim.values() if v == k)
                                      for k in ("no_evidence", "awaiting_review", "partial",
                                                "supported", "challenged", "conflicting", "insufficient")},
                         "reason": reason[:200] if reason else ""}
        version.status = "CURRENT"
        if prev is not None and prev.id != version.id \
                and prev.status in ("CURRENT", "STALE"):
            prev.status = "SUPERSEDED"
            for older in db.query(EvidenceMapVersion).filter(
                    EvidenceMapVersion.case_id == case_id,
                    EvidenceMapVersion.id != version.id,
                    EvidenceMapVersion.status.in_(("CURRENT", "STALE"))).all():
                older.status = "SUPERSEDED"
        db.commit()
        return {"status": "CURRENT", "version_id": version.id,
                "version_number": version.version_number, "reused": False,
                "claims": version.claim_count, "links": version.link_count}
    except Exception as exc:
        db.rollback()
        fail = db.query(EvidenceMapVersion).filter_by(id=version.id).first()
        if fail is None:
            fail = EvidenceMapVersion(organization_id=org_id, case_id=case_id,
                                      version_number=next_no, status="FAILED",
                                      run_ids=run_ids, created_by=requested_by,
                                      error_message=f"{type(exc).__name__}: {str(exc)[:500]}")
            db.add(fail)
        else:
            fail.status = "FAILED"
            fail.error_message = f"{type(exc).__name__}: {str(exc)[:500]}"
        db.commit()
        raise