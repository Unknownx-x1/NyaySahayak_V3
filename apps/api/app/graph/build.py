"""Deterministic Master Case Graph builder over Phase 3 intelligence.

Honesty rules (same as Phase 3, extended to edges):
- ALLEGATION/ADMISSION/DENIAL epistemics are preserved on FACT nodes and on
  ALLEGES/ADMITS/DENIES edges. Allegations never become findings.
- PARTICIPATED_IN is created only when the entity name appears in the event
  sentence itself (intel `entities` link), never from mere same-document
  co-occurrence.
- Financial nodes keep payment_status exactly as extracted; amounts are never
  treated as paid.
- CONTRADICTS_CANDIDATE edges mirror Phase 3 candidates (both passages kept);
  they are review flags, never verdicts.
- POSSIBLE_MATCH edges are AI_INFERRED suggestions between similar but unmerged
  entity nodes; the nodes are never merged silently.
- Every node and edge carries document/page/quote/run provenance. Items with no
  usable provenance get no relationship beyond their DOCUMENT CONTAINS link.
- No LLM is used here, so generation works with the provider absent.
"""
import re
from datetime import UTC, datetime

from app.db.models import (
    ContradictionCandidate,
    Document,
    EvidenceReference,
    ExtractedClaim,
    ExtractedEntity,
    ExtractedEvent,
    ExtractedFact,
    ExtractionRun,
    FinancialRecord,
    GraphEdge,
    GraphNode,
    GraphReviewOverride,
    GraphVersion,
    LegalReference,
)

PERSON_CATS = {"individual", "advocate", "judge", "witness", "government_official"}
ORG_CATS = {"company", "organization", "government_department", "court", "tribunal"}
OTHER_PERSON_HINTS = ("advocate", "counsel", "witness", "judge", "justice", "deponent")

MAX_NODES = 600
MAX_EDGES = 1500


def _now():
    return datetime.now(UTC)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _truncate(s: str, n: int = 200) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n] + "…"


def _latest_run_ids(db, case_id: str) -> list[str]:
    runs = db.query(ExtractionRun).filter_by(case_id=case_id).order_by(ExtractionRun.created_at.desc()).all()
    seen: set[str] = set()
    ids: list[str] = []
    for r in runs:
        if r.document_id not in seen and r.status in ("COMPLETED", "PARTIAL"):
            seen.add(r.document_id)
            ids.append(r.id)
    return ids


def _norm_name(name: str) -> str:
    n = _norm(name)
    n = re.sub(r"^(mr|mrs|ms|miss|dr|shri|smt|kum|m/s)\.?\s+", "", n)
    return n


_COMPANY_RE = re.compile(
    r"\b(pvt|ltd|llp|llc|inc|company|corporation|department|ministry|tribunal|court"
    r"|bank|traders|enterprises|m/s)\b")
_ROLE_ONLY_NAMES = {"plaintiff", "defendant", "petitioner", "respondent", "appellant",
                    "accused", "complainant", "deponent",
                    "the plaintiff", "the defendant", "the petitioner", "the respondent"}


def _is_role_only(norm_name: str) -> bool:
    return norm_name.strip().rstrip(".") in _ROLE_ONLY_NAMES


def _entity_node_type(category: str, name: str) -> str:
    c = (category or "").lower()
    low = _norm(name)
    # A company suffix/prefix is decisive: Phase 3 honorific patterns sometimes
    # tag "M/s ... Pvt Ltd" as individual; the graph must not file a company as a person.
    if _COMPANY_RE.search(low):
        return "ORGANIZATION"
    if c in PERSON_CATS:
        return "PERSON"
    if c in ORG_CATS:
        return "ORGANIZATION"
    return "PERSON"


def _match_entity(norm_name: str, text: str) -> bool:
    t = _norm(text)
    return bool(norm_name) and len(norm_name) > 2 and norm_name in t


def broker_up() -> bool:
    """Fast broker liveness probe (same contract as intel orchestration)."""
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


def mark_stale(db, case_id: str) -> None:
    """Flag the CURRENT graph version STALE. Called after extraction or document
    changes. Never deletes anything; regeneration creates a new snapshot."""
    cur = db.query(GraphVersion).filter_by(case_id=case_id, status="CURRENT").first()
    if cur is not None:
        cur.status = "STALE"
        db.commit()


def compute_stale(db, case_id: str, version: GraphVersion) -> bool:
    """A version is stale when newer extraction runs, documents, or reviewed
    intelligence exist beyond its snapshot."""
    if version.status in ("GENERATING", "FAILED"):
        return False
    if version.status == "STALE":
        return True
    latest = set(_latest_run_ids(db, case_id))
    if set(version.run_ids or []) != latest:
        return True
    created = version.created_at
    if created is None:
        return True
    from app.db.models import Document as _Doc
    newer_doc = db.query(_Doc).filter(
        _Doc.case_id == case_id,
        _Doc.processed_at.is_not(None),
        _Doc.processed_at > created).first()
    if newer_doc is not None:
        return True
    for model in (ExtractedEntity, ExtractedFact, ExtractedClaim, ExtractedEvent,
                  LegalReference, EvidenceReference, FinancialRecord, ContradictionCandidate):
        hit = db.query(model.id).filter(
            model.case_id == case_id, model.updated_at > created).first()
        if hit is not None:
            return True
    return False


def _overrides(db, case_id: str) -> dict[tuple[str, str], GraphReviewOverride]:
    rows = db.query(GraphReviewOverride).filter_by(case_id=case_id).all()
    return {(r.target_kind, r.target_key): r for r in rows}


def build_graph(case_id: str, db, requested_by: str | None = None, reason: str = "") -> dict:
    """Idempotent, deterministic regeneration. On success the new version is
    CURRENT and older CURRENT/STALE successes become SUPERSEDED. On failure the
    previous good snapshot is preserved and a FAILED version records the error."""
    from app.db.models import Case
    case = db.get(Case, case_id)
    if not case:
        return {"status": "missing"}
    org_id = case.organization_id
    run_ids = _latest_run_ids(db, case_id)
    if not run_ids:
        raise ValueError("No completed extractions for this case yet.")

    prev_current = db.query(GraphVersion).filter(
        GraphVersion.case_id == case_id,
        GraphVersion.status.in_(("CURRENT", "STALE"))).order_by(
        GraphVersion.version_number.desc()).first()
    next_no = (db.query(GraphVersion).filter_by(case_id=case_id).count() or 0) + 1
    # Idempotency: same run set + a healthy current snapshot -> reuse it.
    if prev_current is not None and prev_current.status == "CURRENT" \
            and set(prev_current.run_ids or []) == set(run_ids) \
            and not compute_stale(db, case_id, prev_current):
        return {"status": "CURRENT", "version_id": prev_current.id,
                "version_number": prev_current.version_number, "reused": True,
                "nodes": prev_current.node_count, "edges": prev_current.edge_count}

    version = GraphVersion(organization_id=org_id, case_id=case_id, version_number=next_no,
                           status="GENERATING", run_ids=run_ids, document_ids=[],
                           created_by=requested_by)
    db.add(version)
    db.flush()
    try:
        docs = db.query(Document).filter_by(case_id=case_id).all()
        doc_by_id = {d.id: d for d in docs}
        version.document_ids = [d.id for d in docs]
        nodes: dict[str, dict] = {}
        edges: dict[str, dict] = {}

        def add_node(node_type: str, node_key: str, label: str, source_kind: str = "",
                     source_id: str = "", document_id: str | None = None,
                     page_number: int | None = None, quote_text: str = "",
                     run_id: str = "", origin: str = "EXPLICIT",
                     confidence: float = 0.5, epistemic: str = "",
                     meta: dict | None = None) -> dict | None:
            if len(nodes) >= MAX_NODES:
                return None
            if node_key in nodes:
                return nodes[node_key]
            nodes[node_key] = {"node_type": node_type, "node_key": node_key,
                               "label": _truncate(label, 200) or node_type.title(),
                               "source_kind": source_kind, "source_id": source_id,
                               "document_id": document_id, "page_number": page_number,
                               "quote_text": (quote_text or "")[:2000],
                               "extraction_run_id": run_id, "origin": origin,
                               "confidence": max(0.0, min(1.0, float(confidence or 0.5))),
                               "epistemic": epistemic, "meta": meta or {}}
            return nodes[node_key]

        def add_edge(edge_type: str, sk: str, tk: str, origin: str = "EXPLICIT",
                     confidence: float = 0.5, document_id: str | None = None,
                     page_number: int | None = None, quote_text: str = "",
                     provenance: dict | None = None) -> dict | None:
            if len(edges) >= MAX_EDGES:
                return None
            if sk == tk or sk not in nodes or tk not in nodes:
                return None  # never invent endpoints or self-links
            edge_key = f"{edge_type}:{sk}=>{tk}"
            if edge_key in edges:
                return edges[edge_key]
            edges[edge_key] = {"edge_type": edge_type, "edge_key": edge_key,
                               "source_key": sk, "target_key": tk, "origin": origin,
                               "confidence": max(0.0, min(1.0, float(confidence or 0.5))),
                               "document_id": document_id, "page_number": page_number,
                               "quote_text": (quote_text or "")[:2000],
                               "provenance": provenance or {}}
            return edges[edge_key]

        # DOCUMENT nodes first (stable anchors for CONTAINS links).
        for d in docs:
            add_node("DOCUMENT", f"DOCUMENT:document:{d.id}",
                     d.original_filename or "Document",
                     source_kind="document", source_id=d.id, document_id=d.id,
                     page_number=None, quote_text="", run_id="",
                     origin="EXPLICIT", confidence=1.0,
                     meta={"mime_type": d.mime_type, "page_count": d.page_count,
                           "processing_status": d.processing_status,
                           "category": d.document_category})

        # Entities: merge exact normalized matches within the case (conservative:
        # only identical normalized names merge; near-matches stay separate with
        # a POSSIBLE_MATCH suggestion edge).
        entities = db.query(ExtractedEntity).filter(
            ExtractedEntity.extraction_run_id.in_(run_ids)).all()
        ent_by_norm: dict[str, list] = {}
        for e in entities:
            if _is_role_only(e.normalized_name or ""):
                continue  # bare role words ("the plaintiff") are not identities
            ent_by_norm.setdefault(e.normalized_name, []).append(e)
        # Representative mention per normalized entity: entity rows carry no page
        # themselves; their EntityMention rows are the page-level provenance.
        from app.db.models import EntityMention as _EntityMention
        mention_by_norm: dict[str, dict] = {}
        if ent_by_norm:
            ent_ids = [r.id for rows in ent_by_norm.values() for r in rows]
            norm_of_id = {r.id: n for n, rows in ent_by_norm.items() for r in rows}
            for m in db.query(_EntityMention).filter(
                    _EntityMention.entity_id.in_(ent_ids)).order_by(
                    _EntityMention.page_number).limit(2000).all():
                mention_by_norm.setdefault(norm_of_id.get(m.entity_id, ""), {
                    "page_number": m.page_number, "quote_text": m.quote_text})
        ent_node_of_norm: dict[str, str] = {}
        for norm, rows in ent_by_norm.items():
            rows.sort(key=lambda r: (r.created_at is None, r.created_at))
            first = rows[0]
            ntype = _entity_node_type(first.category, first.name_as_written)
            doc_ids = sorted({r.document_id for r in rows})
            pages = sorted({r.page_number for r in rows if r.page_number})
            key = f"{ntype}:entity:{norm}"
            meta = {"category": first.category, "roles": sorted({r for row in rows for r in (row.roles or [])}),
                    "aliases": sorted({a for row in rows for a in (row.aliases or [])})[:10],
                    "name_as_written": first.name_as_written,
                    "merged_records": len(rows), "document_ids": doc_ids, "pages": pages[:20],
                    "extraction_item_ids": [r.id for r in rows[:20]]}
            mention = mention_by_norm.get(norm) or {}
            rep_page = mention.get("page_number", first.page_number)
            rep_quote = mention.get("quote_text", "") or first.quote_text
            add_node(ntype, key, first.name_as_written, source_kind="entity",
                     source_id=first.id, document_id=first.document_id,
                     page_number=rep_page, quote_text=rep_quote,
                     run_id=first.extraction_run_id, origin="EXPLICIT",
                     confidence=max(float(r.confidence or 0.5) for r in rows),
                     meta=meta)
            ent_node_of_norm[norm] = key
            dkey = f"DOCUMENT:document:{first.document_id}"
            if dkey in nodes:
                add_edge("INVOLVES", dkey, key, origin="EXPLICIT",
                         confidence=float(first.confidence or 0.5),
                         document_id=first.document_id, page_number=rep_page,
                         quote_text=rep_quote,
                         provenance={"source_kind": "entity", "source_id": first.id,
                                     "extraction_run_id": first.extraction_run_id})

        facts = db.query(ExtractedFact).filter(ExtractedFact.extraction_run_id.in_(run_ids)).all()
        fact_node_of_id: dict[str, str] = {}
        for f in facts:
            key = f"FACT:fact:{f.id}"
            label = f.corrected_text if f.review_status == "CORRECTED" and f.corrected_text else f.statement_text
            add_node("FACT", key, label, source_kind="fact", source_id=f.id,
                     document_id=f.document_id, page_number=f.page_number,
                     quote_text=f.quote_text or f.statement_text, run_id=f.extraction_run_id,
                     origin="AI_INFERRED" if f.epistemic == "AI_INFERENCE" else "EXPLICIT",
                     confidence=float(f.confidence or 0.5), epistemic=f.epistemic,
                     meta={"fact_category": f.fact_category, "attributed_to": f.attributed_to,
                           "linked_entities": f.entities or [],
                           "review_status_source": f.review_status})
            fact_node_of_id[f.id] = key
            dkey = f"DOCUMENT:document:{f.document_id}"
            if dkey in nodes:
                add_edge("CONTAINS", dkey, key, origin="EXPLICIT",
                         confidence=float(f.confidence or 0.5),
                         document_id=f.document_id, page_number=f.page_number,
                         quote_text=f.quote_text or f.statement_text,
                         provenance={"source_kind": "fact", "source_id": f.id,
                                     "extraction_run_id": f.extraction_run_id,
                                     "epistemic": f.epistemic})
            # Allegation/admission/denial edges only on explicit textual links.
            etype = {"ALLEGATION": "ALLEGES", "ADMISSION": "ADMITS", "DENIAL": "DENIES"}.get(f.epistemic)
            if etype:
                attr = _norm_name(f.attributed_to or "")
                for norm, nkey in ent_node_of_norm.items():
                    if (attr and (attr == norm or attr in norm or norm in attr)) \
                            or (norm in (f.entities or []) or _match_entity(norm, f.statement_text)):
                        # For ALLEGES without attribution, require the name in the
                        # fact sentence itself (same-sentence evidence, not same-doc).
                        if etype == "ALLEGES" and not attr and not _match_entity(norm, f.statement_text):
                            continue
                        add_edge(etype, nkey, key, origin="EXPLICIT",
                                 confidence=float(f.confidence or 0.5),
                                 document_id=f.document_id, page_number=f.page_number,
                                 quote_text=f.quote_text or f.statement_text,
                                 provenance={"source_kind": "fact", "source_id": f.id,
                                             "extraction_run_id": f.extraction_run_id,
                                             "epistemic": f.epistemic,
                                             "attributed_to": f.attributed_to})
                # unattributed allegations keep only their CONTAINS link: no invented claimant.

        claims = db.query(ExtractedClaim).filter(ExtractedClaim.extraction_run_id.in_(run_ids)).all()
        claim_node_of_id: dict[str, str] = {}
        for c in claims:
            key = f"CLAIM:claim:{c.id}"
            label = c.title or c.description
            add_node("CLAIM", key, label, source_kind="claim", source_id=c.id,
                     document_id=c.document_id, page_number=c.page_number,
                     quote_text=c.quote_text or (c.supporting_quotes or [""])[0],
                     run_id=c.extraction_run_id, origin="EXPLICIT",
                     confidence=float(c.confidence or 0.5),
                     meta={"claim_kind": c.claim_kind, "claimant": c.claimant,
                           "opposing_party": c.opposing_party,
                           "relief_requested": (c.relief_requested or "")[:500]})
            claim_node_of_id[c.id] = key
            dkey = f"DOCUMENT:document:{c.document_id}"
            if dkey in nodes:
                add_edge("CONTAINS", dkey, key, origin="EXPLICIT",
                         confidence=float(c.confidence or 0.5),
                         document_id=c.document_id, page_number=c.page_number,
                         quote_text=c.quote_text,
                         provenance={"source_kind": "claim", "source_id": c.id,
                                     "extraction_run_id": c.extraction_run_id,
                                     "claim_kind": c.claim_kind})
            for norm, nkey in ent_node_of_norm.items():
                if _match_entity(norm, c.claimant or ""):
                    add_edge("CLAIMED_BY", key, nkey, origin="EXPLICIT",
                             confidence=float(c.confidence or 0.5),
                             document_id=c.document_id, page_number=c.page_number,
                             quote_text=c.quote_text,
                             provenance={"source_kind": "claim", "source_id": c.id,
                                         "claimant": c.claimant})

        events = db.query(ExtractedEvent).filter(ExtractedEvent.extraction_run_id.in_(run_ids)).all()
        event_node_of_id: dict[str, str] = {}
        for e in events:
            key = f"EVENT:event:{e.id}"
            add_node("EVENT", key, e.description, source_kind="event", source_id=e.id,
                     document_id=e.document_id, page_number=e.page_number,
                     quote_text=e.quote_text or e.description, run_id=e.extraction_run_id,
                     origin="EXPLICIT", confidence=float(e.confidence or 0.5),
                     meta={"event_category": e.event_category, "date_as_written": e.date_as_written,
                           "normalized_date": e.normalized_date, "date_precision": e.date_precision,
                           "linked_entities": e.entities or []})
            event_node_of_id[e.id] = key
            dkey = f"DOCUMENT:document:{e.document_id}"
            if dkey in nodes:
                add_edge("CONTAINS", dkey, key, origin="EXPLICIT",
                         confidence=float(e.confidence or 0.5),
                         document_id=e.document_id, page_number=e.page_number,
                         quote_text=e.quote_text or e.description,
                         provenance={"source_kind": "event", "source_id": e.id,
                                     "extraction_run_id": e.extraction_run_id})
            for norm, nkey in ent_node_of_norm.items():
                if norm in (e.entities or []) or _match_entity(norm, e.description):
                    add_edge("PARTICIPATED_IN", nkey, key, origin="EXPLICIT",
                             confidence=min(0.7, float(e.confidence or 0.5)),
                             document_id=e.document_id, page_number=e.page_number,
                             quote_text=e.quote_text or e.description,
                             provenance={"source_kind": "event", "source_id": e.id,
                                         "note": "name appears in the event sentence"})

        evidences = db.query(EvidenceReference).filter(EvidenceReference.extraction_run_id.in_(run_ids)).all()
        for e in evidences:
            key = f"EVIDENCE:evidence:{e.id}"
            add_node("EVIDENCE", key, e.exhibit_ref or e.description,
                     source_kind="evidence", source_id=e.id,
                     document_id=e.document_id, page_number=e.page_number,
                     quote_text=e.quote_text or e.description, run_id=e.extraction_run_id,
                     origin="EXPLICIT", confidence=float(e.confidence or 0.5),
                     meta={"evidence_type": e.evidence_type, "exhibit_ref": e.exhibit_ref,
                           "related_party": e.related_party, "evidence_presence": e.evidence_presence})
            dkey = f"DOCUMENT:document:{e.document_id}"
            if dkey in nodes:
                et = "ATTACHED_TO" if e.evidence_presence in ("attached", "contained") else "CONTAINS"
                if et == "CONTAINS":
                    add_edge(et, dkey, key, origin="EXPLICIT",
                             confidence=float(e.confidence or 0.5),
                             document_id=e.document_id, page_number=e.page_number,
                             quote_text=e.quote_text or e.description,
                             provenance={"source_kind": "evidence", "source_id": e.id,
                                         "evidence_presence": e.evidence_presence})
                else:
                    add_edge(et, key, dkey, origin="EXPLICIT",
                             confidence=float(e.confidence or 0.5),
                             document_id=e.document_id, page_number=e.page_number,
                             quote_text=e.quote_text or e.description,
                             provenance={"source_kind": "evidence", "source_id": e.id,
                                         "evidence_presence": e.evidence_presence})
            if e.related_party:
                for norm, nkey in ent_node_of_norm.items():
                    if _match_entity(norm, e.related_party):
                        add_edge("REFERS_TO", key, nkey, origin="EXPLICIT",
                                 confidence=0.6, document_id=e.document_id,
                                 page_number=e.page_number,
                                 quote_text=e.quote_text or e.description,
                                 provenance={"source_kind": "evidence", "source_id": e.id,
                                             "related_party": e.related_party})
                        break

        legals = db.query(LegalReference).filter(LegalReference.extraction_run_id.in_(run_ids)).all()
        for r in legals:
            key = f"LEGAL_REFERENCE:legal:{r.id}"
            label = " ".join(p for p in [r.act_name, r.provision, r.article_rule, r.citation_string, r.case_name] if p) or "Legal reference"
            add_node("LEGAL_REFERENCE", key, label, source_kind="legal_reference", source_id=r.id,
                     document_id=r.document_id, page_number=r.page_number,
                     quote_text=r.quote_text or r.exact_text, run_id=r.extraction_run_id,
                     origin="EXPLICIT", confidence=float(r.confidence or 0.5),
                     meta={"act_name": r.act_name, "provision": r.provision,
                           "subsection": r.subsection, "article_rule": r.article_rule,
                           "case_name": r.case_name, "citation_string": r.citation_string})
            dkey = f"DOCUMENT:document:{r.document_id}"
            if dkey in nodes:
                add_edge("CITES", dkey, key, origin="EXPLICIT",
                         confidence=float(r.confidence or 0.5),
                         document_id=r.document_id, page_number=r.page_number,
                         quote_text=r.quote_text or r.exact_text,
                         provenance={"source_kind": "legal_reference", "source_id": r.id})

        fins = db.query(FinancialRecord).filter(FinancialRecord.extraction_run_id.in_(run_ids)).all()
        fin_node_of_id: dict[str, str] = {}
        for fr in fins:
            key = f"FINANCIAL_RECORD:financial:{fr.id}"
            add_node("FINANCIAL_RECORD", key, fr.amount_text, source_kind="financial",
                     source_id=fr.id, document_id=fr.document_id, page_number=fr.page_number,
                     quote_text=fr.quote_text or fr.amount_text, run_id=fr.extraction_run_id,
                     origin="EXPLICIT", confidence=float(fr.confidence or 0.5),
                     meta={"amount_value": fr.amount_value, "currency": fr.currency,
                           "fin_category": fr.fin_category, "payer": fr.payer, "payee": fr.payee,
                           "payment_status": fr.payment_status})
            fin_node_of_id[fr.id] = key
            dkey = f"DOCUMENT:document:{fr.document_id}"
            if dkey in nodes:
                add_edge("CONTAINS", dkey, key, origin="EXPLICIT",
                         confidence=float(fr.confidence or 0.5),
                         document_id=fr.document_id, page_number=fr.page_number,
                         quote_text=fr.quote_text or fr.amount_text,
                         provenance={"source_kind": "financial", "source_id": fr.id,
                                     "payment_status": fr.payment_status})
            for norm, nkey in ent_node_of_norm.items():
                if (fr.payer and _match_entity(norm, fr.payer)) or (fr.payee and _match_entity(norm, fr.payee)):
                    add_edge("RELATES_TO", key, nkey, origin="EXPLICIT",
                             confidence=0.6, document_id=fr.document_id,
                             page_number=fr.page_number,
                             quote_text=fr.quote_text or fr.amount_text,
                             provenance={"source_kind": "financial", "source_id": fr.id,
                                         "payer": fr.payer, "payee": fr.payee,
                                         "payment_status": fr.payment_status})
                    break

        # Contradiction candidates become review-flag edges between the closest
        # matching FACT/FINANCIAL/EVENT nodes (fallback: document-document link
        # so both passages stay reachable). Never a verdict: flagged PENDING_REVIEW.
        cands = db.query(ContradictionCandidate).filter(
            ContradictionCandidate.extraction_run_id.in_(run_ids)).all()
        stmt_to_fact = {}
        for f in facts:
            stmt_to_fact.setdefault((f.document_id, _norm(f.statement_text)[:120]), fact_node_of_id.get(f.id))
        for c in cands:
            a = stmt_to_fact.get((c.document_a_id, _norm(c.statement_a)[:120]))
            b = stmt_to_fact.get((c.document_b_id, _norm(c.statement_b)[:120]))
            if a is None:
                a = next((k for (d, s), k in stmt_to_fact.items() if d == c.document_a_id), None)
            if b is None:
                b = next((k for (d, s), k in stmt_to_fact.items() if d == c.document_b_id), None)
            if a and b and a != b:
                add_edge("CONTRADICTS_CANDIDATE", a, b, origin="AI_INFERRED",
                         confidence=0.55, document_id=c.document_id,
                         page_number=c.page_a, quote_text=c.statement_a[:1000],
                         provenance={"source_kind": "contradiction", "source_id": c.id,
                                     "statement_a": c.statement_a[:1000],
                                     "document_a_id": c.document_a_id, "page_a": c.page_a,
                                     "statement_b": c.statement_b[:1000],
                                     "document_b_id": c.document_b_id, "page_b": c.page_b,
                                     "reason": c.reason,
                                     "warning": "Potential contradiction — requires human review."})
            else:
                da, dbk = f"DOCUMENT:document:{c.document_a_id}", f"DOCUMENT:document:{c.document_b_id}"
                if da in nodes and dbk in nodes and da != dbk:
                    add_edge("CONTRADICTS_CANDIDATE", da, dbk, origin="AI_INFERRED",
                             confidence=0.5, document_id=c.document_id,
                             page_number=c.page_a, quote_text=c.statement_a[:1000],
                             provenance={"source_kind": "contradiction", "source_id": c.id,
                                         "statement_a": c.statement_a[:1000],
                                         "document_a_id": c.document_a_id, "page_a": c.page_a,
                                         "statement_b": c.statement_b[:1000],
                                         "document_b_id": c.document_b_id, "page_b": c.page_b,
                                         "reason": c.reason,
                                         "warning": "Potential contradiction — requires human review."})

        # Possible entity matches: same first token, different full names.
        by_first: dict[str, list[str]] = {}
        for norm in ent_by_norm:
            first = norm.split(" ")[0] if norm else ""
            if len(first) > 2:
                by_first.setdefault(first, []).append(norm)
        for first, norms in by_first.items():
            uniq = sorted(set(norms))
            if len(uniq) < 2:
                continue
            for i in range(len(uniq)):
                for j in range(i + 1, len(uniq)):
                    ki, kj = ent_node_of_norm.get(uniq[i]), ent_node_of_norm.get(uniq[j])
                    if not ki or not kj or ki == kj:
                        continue
                    if nodes[ki]["node_type"] != nodes[kj]["node_type"]:
                        continue
                    add_edge("POSSIBLE_MATCH", ki, kj, origin="AI_INFERRED",
                             confidence=0.45, quote_text="",
                             provenance={"reason": f"Similar names share '{first}'; kept separate pending review.",
                                         "warning": "Possible match — do not merge without human review."})

        if not nodes:
            raise ValueError("No graphable intelligence for this case yet.")

        # Persist snapshot + apply surviving human overrides.
        ovr = _overrides(db, case_id)
        id_by_key: dict[str, str] = {}
        for nk, n in nodes.items():
            row = GraphNode(version_id=version.id, organization_id=org_id, case_id=case_id,
                            node_type=n["node_type"], node_key=nk, label=n["label"],
                            source_kind=n["source_kind"], source_id=n["source_id"],
                            document_id=n["document_id"] if n["document_id"] in doc_by_id else None,
                            page_number=n["page_number"], quote_text=n["quote_text"],
                            extraction_run_id=n["extraction_run_id"], origin=n["origin"],
                            confidence=n["confidence"], epistemic=n["epistemic"], meta=n["meta"])
            o = ovr.get(("node", nk))
            if o is not None:
                row.review_status = o.review_status
                row.reviewer_note = o.reviewer_note or row.reviewer_note
                row.reviewed_by = o.reviewed_by
                row.reviewed_at = o.updated_at
                if o.corrected_label:
                    row.label = o.corrected_label[:500]
            db.add(row)
            db.flush()
            id_by_key[nk] = row.id
        for ek, e in edges.items():
            if e["source_key"] not in id_by_key or e["target_key"] not in id_by_key:
                continue
            row = GraphEdge(version_id=version.id, organization_id=org_id, case_id=case_id,
                            edge_type=e["edge_type"], edge_key=ek,
                            source_node_id=id_by_key[e["source_key"]],
                            target_node_id=id_by_key[e["target_key"]],
                            origin=e["origin"], confidence=e["confidence"],
                            document_id=e["document_id"] if (e["document_id"] in doc_by_id) else None,
                            page_number=e["page_number"], quote_text=e["quote_text"],
                            provenance=e["provenance"])
            o = ovr.get(("edge", ek))
            if o is not None:
                row.review_status = o.review_status
                row.reviewer_note = o.reviewer_note or row.reviewer_note
                row.reviewed_by = o.reviewed_by
                row.reviewed_at = o.updated_at
            db.add(row)
        db.flush()
        version.node_count = len(id_by_key)
        version.edge_count = db.query(GraphEdge).filter_by(version_id=version.id).count()
        version.stats = {"nodes": version.node_count, "edges": version.edge_count,
                         "runs": len(run_ids), "documents": len(docs),
                         "reason": reason[:200] if reason else ""}
        version.status = "CURRENT"
        if prev_current is not None and prev_current.id != version.id \
                and prev_current.status in ("CURRENT", "STALE"):
            prev_current.status = "SUPERSEDED"
            # anything older still marked CURRENT/STALE also retires
            for older in db.query(GraphVersion).filter(
                    GraphVersion.case_id == case_id,
                    GraphVersion.id != version.id,
                    GraphVersion.status.in_(("CURRENT", "STALE"))).all():
                older.status = "SUPERSEDED"
        db.commit()
        return {"status": "CURRENT", "version_id": version.id,
                "version_number": version.version_number, "reused": False,
                "nodes": version.node_count, "edges": version.edge_count}
    except Exception as exc:
        db.rollback()
        # Preserve the last good snapshot: record FAILED separately.
        fail = db.query(GraphVersion).filter_by(id=version.id).first()
        if fail is None:
            fail = GraphVersion(organization_id=org_id, case_id=case_id,
                                version_number=next_no, status="FAILED",
                                run_ids=run_ids, created_by=requested_by,
                                error_message=f"{type(exc).__name__}: {str(exc)[:500]}")
            db.add(fail)
        else:
            fail.status = "FAILED"
            fail.error_message = f"{type(exc).__name__}: {str(exc)[:500]}"
        db.commit()
        raise
