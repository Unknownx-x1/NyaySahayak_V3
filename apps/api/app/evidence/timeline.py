"""Deterministic case timeline over Phase 3 events.

Honesty rules (extend Phases 3/5 to chronology):
- Occurrence dates are verbatim intel copies (or human corrections). Uncertain
  dates are never normalized into exact ones; the original expression is kept.
- Document dates (processed_at) are stored separately and never used for
  ordering; sort uses only occurrence dates, undated entries sort last.
- Conflicts are review flags: both statements preserved, neither date selected.
- Events that cannot be placed stay listed (UNDATED), never discarded.
- Related claims/evidence are overlap candidates (clearly marked), not findings.
- No LLM is used; generation works with the provider absent.
"""
from datetime import UTC, datetime

from app.db.models import (
    Document,
    EvidenceReference,
    ExtractedClaim,
    ExtractedEvent,
    FinancialRecord,
    TimelineConflict,
    TimelineEntry,
    TimelineEntryOverride,
    TimelineVersion,
)
from app.evidence.mapping import _latest_run_ids, _overlap
from app.evidence.schemas import date_status_for, sort_key_for

MAX_ENTRIES = 1000
MAX_CONFLICTS = 50


def _now():
    return datetime.now(UTC)


def mark_timeline_stale(db, case_id: str) -> None:
    cur = db.query(TimelineVersion).filter_by(case_id=case_id, status="CURRENT").first()
    if cur is not None:
        cur.status = "STALE"
        db.commit()


def compute_timeline_stale(db, case_id: str, version: TimelineVersion) -> bool:
    if version.status in ("GENERATING", "FAILED"):
        return False
    if version.status == "STALE":
        return True
    if set(version.run_ids or []) != set(_latest_run_ids(db, case_id)):
        return True
    created = version.created_at
    if created is None:
        return True
    if db.query(Document).filter(Document.case_id == case_id, Document.processed_at.is_not(None),
                                 Document.processed_at > created).first() is not None:
        return True
    for model in (ExtractedEvent, ExtractedClaim, EvidenceReference, FinancialRecord,
                  TimelineEntryOverride):
        if db.query(model.id).filter(model.case_id == case_id, model.updated_at > created).first() is not None:
            return True
    return False


def _doc_dates(docs: list) -> dict[str, tuple[str | None, str]]:
    out = {}
    for d in docs:
        ts = d.processed_at or d.created_at
        src = "processed_at" if d.processed_at else ("created_at" if d.created_at else "unknown")
        out[d.id] = (ts.isoformat()[:19] if ts is not None else None, src)
    return out


def _graph_keys(db, case_id: str, event_ids: set[str]) -> dict[str, str]:
    from app.db.models import GraphNode, GraphVersion
    gv = (db.query(GraphVersion).filter_by(case_id=case_id)
          .filter(GraphVersion.status.in_(("CURRENT", "STALE")))
          .order_by(GraphVersion.version_number.desc()).first())
    if gv is None:
        return {}
    out = {}
    for n in db.query(GraphNode).filter_by(version_id=gv.id).filter(
            GraphNode.node_type == "EVENT").all():
        if n.source_id in event_ids:
            out[n.source_id] = n.node_key
    return out


def _overrides(db, case_id: str) -> dict[str, TimelineEntryOverride]:
    return {o.entry_key: o for o in db.query(TimelineEntryOverride).filter_by(case_id=case_id).all()}


def _claim_texts(claims: list) -> list[tuple[str, str]]:
    return [(c.id, " ".join([c.title or "", c.description or ""])) for c in claims]


def build_timeline(case_id: str, db, requested_by: str | None = None, reason: str = "") -> dict:
    """Idempotent deterministic regeneration. Failure preserves the last snapshot."""
    from app.db.models import Case
    case = db.get(Case, case_id)
    if not case:
        return {"status": "missing"}
    org_id = case.organization_id
    run_ids = _latest_run_ids(db, case_id)
    if not run_ids:
        raise ValueError("No completed extractions for this case yet.")

    prev = db.query(TimelineVersion).filter(
        TimelineVersion.case_id == case_id,
        TimelineVersion.status.in_(("CURRENT", "STALE"))).order_by(
        TimelineVersion.version_number.desc()).first()
    next_no = (db.query(TimelineVersion).filter_by(case_id=case_id).count() or 0) + 1
    if prev is not None and prev.status == "CURRENT" \
            and set(prev.run_ids or []) == set(run_ids) \
            and not compute_timeline_stale(db, case_id, prev):
        return {"status": "CURRENT", "version_id": prev.id,
                "version_number": prev.version_number, "reused": True,
                "events": prev.event_count, "conflicts": prev.conflict_count}

    version = TimelineVersion(organization_id=org_id, case_id=case_id, version_number=next_no,
                              status="GENERATING", run_ids=run_ids, document_ids=[],
                              created_by=requested_by)
    db.add(version)
    db.flush()
    try:
        docs = db.query(Document).filter_by(case_id=case_id).all()
        doc_by_id = {d.id: d for d in docs}
        version.document_ids = [d.id for d in docs]
        doc_dates = _doc_dates(docs)
        events = db.query(ExtractedEvent).filter(
            ExtractedEvent.extraction_run_id.in_(run_ids)).order_by(
            ExtractedEvent.created_at.asc()).limit(MAX_ENTRIES).all()
        claims = db.query(ExtractedClaim).filter(ExtractedClaim.extraction_run_id.in_(run_ids)).all()
        evs = db.query(EvidenceReference).filter(EvidenceReference.extraction_run_id.in_(run_ids)).all()
        fins = db.query(FinancialRecord).filter(FinancialRecord.extraction_run_id.in_(run_ids)).all()
        if not events:
            raise ValueError("No extracted events for this case yet.")

        claim_txt = _claim_texts(claims)
        ev_txt = [(e.id, e.description or "") for e in evs] + \
                 [(f.id, f.quote_text or f.amount_text or "") for f in fins]
        gkeys = _graph_keys(db, case_id, {e.id for e in events})
        ovr = _overrides(db, case_id)

        entries: dict[str, dict] = {}

        def add_entry(e: ExtractedEvent) -> None:
            key = f"event:{e.id}"
            if key in entries:
                return
            o = ovr.get(key)
            as_written = o.corrected_date_as_written if o and o.corrected_date_as_written else (e.date_as_written or "")
            normalized = o.corrected_normalized_date if o and (o.corrected_normalized_date or o.corrected_date_as_written) else e.normalized_date
            precision = o.corrected_precision if o and o.corrected_precision else (e.date_precision or "unknown")
            if o and o.corrected_date_as_written and not o.corrected_normalized_date:
                normalized, precision = None, "unknown"
            status = date_status_for(precision, normalized, as_written)
            doc_date, doc_src = doc_dates.get(e.document_id, (None, "unknown"))
            related_claims = [cid for cid, txt in claim_txt if _overlap(e.description or "", txt) >= 0.35][:10]
            related_evs = [eid for eid, txt in ev_txt if _overlap(e.description or "", txt) >= 0.35][:10]
            desc = e.description or ""
            entries[key] = {"entry_key": key, "event_id": e.id, "description": desc[:2000],
                            "event_category": e.event_category or "other",
                            "date_as_written": as_written[:200], "normalized_date": normalized,
                            "date_precision": precision, "date_status": status,
                            "sort_key": sort_key_for(normalized),
                            "document_date": doc_date, "document_id": e.document_id,
                            "page_number": e.page_number,
                            "quote_text": (e.quote_text or e.description or "")[:2000],
                            "extraction_run_id": e.extraction_run_id,
                            "entities": list(e.entities or []),
                            "related_claim_ids": related_claims, "related_evidence_ids": related_evs,
                            "origin": "EXPLICIT", "confidence": float(e.confidence or 0.5),
                            "graph_node_key": gkeys.get(e.id, ""),
                            "provenance": {"event_category": e.event_category or "other",
                                           "occurrence_source": "human correction" if o and o.corrected_date_as_written else "extracted event",
                                           "document_date_source": doc_src,
                                           "related_claims_note": "Textual overlap candidates, not findings.",
                                           "related_evidence_note": "Textual overlap candidates, not findings.",
                                           "extraction_run_id": e.extraction_run_id,
                                           "review_status_source": e.review_status}}

        for e in events:
            add_entry(e)

        # Conflict detection: same apparent event, different normalized dates.
        conflicts: list[dict] = []
        keys = list(entries.keys())
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                if len(conflicts) >= MAX_CONFLICTS:
                    break
                a, b = entries[keys[i]], entries[keys[j]]
                if a["document_id"] == b["document_id"]:
                    continue
                if not a["normalized_date"] or not b["normalized_date"]:
                    continue
                if a["normalized_date"] == b["normalized_date"]:
                    continue
                if _overlap(a["description"], b["description"]) < 0.45:
                    continue
                gid = f"grp-{len(conflicts) + 1:03d}"
                a["conflict_group_id"] = gid
                b["conflict_group_id"] = gid
                conflicts.append({"conflict_group_id": gid,
                                  "entry_keys": [a["entry_key"], b["entry_key"]],
                                  "reason": "Similar events carry different dates across documents. "
                                            "Potential inconsistency — review required.",
                                  "statements": [
                                      {"entry_key": a["entry_key"], "document_id": a["document_id"],
                                       "page_number": a["page_number"],
                                       "date_as_written": a["date_as_written"],
                                       "normalized_date": a["normalized_date"],
                                       "quote": a["quote_text"][:500]},
                                      {"entry_key": b["entry_key"], "document_id": b["document_id"],
                                       "page_number": b["page_number"],
                                       "date_as_written": b["date_as_written"],
                                       "normalized_date": b["normalized_date"],
                                       "quote": b["quote_text"][:500]}]})
            if len(conflicts) >= MAX_CONFLICTS:
                break

        for key, en in entries.items():
            row = TimelineEntry(version_id=version.id, organization_id=org_id, case_id=case_id,
                                entry_key=key, event_id=en["event_id"], description=en["description"],
                                event_category=en["event_category"],
                                date_as_written=en["date_as_written"],
                                normalized_date=en["normalized_date"],
                                date_precision=en["date_precision"], date_status=en["date_status"],
                                sort_key=en["sort_key"], document_date=en["document_date"],
                                document_id=en["document_id"] if en["document_id"] in doc_by_id else None,
                                page_number=en["page_number"], quote_text=en["quote_text"],
                                extraction_run_id=en["extraction_run_id"], entities=en["entities"],
                                related_claim_ids=en["related_claim_ids"],
                                related_evidence_ids=en["related_evidence_ids"],
                                origin=en["origin"], confidence=en["confidence"],
                                conflict_group_id=en.get("conflict_group_id"),
                                graph_node_key=en["graph_node_key"],
                                provenance=en["provenance"])
            o = ovr.get(key)
            if o is not None:
                row.review_status = o.review_status
                row.reviewer_note = o.reviewer_note or row.reviewer_note
                row.reviewed_by = o.reviewed_by
                row.reviewed_at = o.updated_at
            db.add(row)
        db.flush()

        id_by_key = {r.entry_key: r.id for r in
                     db.query(TimelineEntry).filter_by(version_id=version.id).all()}
        for cf in conflicts:
            eids = [id_by_key[k] for k in cf["entry_keys"] if k in id_by_key]
            if len(eids) < 2:
                continue
            db.add(TimelineConflict(version_id=version.id, organization_id=org_id, case_id=case_id,
                                    conflict_group_id=cf["conflict_group_id"], entry_ids=eids,
                                    reason=cf["reason"], statements=cf["statements"]))
        db.flush()
        n_undated = sum(1 for en in entries.values() if en["date_status"] == "UNDATED")
        n_exact = sum(1 for en in entries.values() if en["date_status"] == "EXACT")
        n_approx = sum(1 for en in entries.values() if en["date_status"] == "APPROXIMATE")
        n_uncertain = sum(1 for en in entries.values() if en["date_status"] == "UNCERTAIN")
        n_conf = db.query(TimelineConflict).filter_by(version_id=version.id).count()
        version.event_count = len(entries)
        version.conflict_count = n_conf
        version.undated_count = n_undated
        version.stats = {"events": len(entries), "conflicts": n_conf, "undated": n_undated,
                         "exact": n_exact, "approximate": n_approx, "uncertain": n_uncertain,
                         "reason": reason[:200] if reason else ""}
        version.status = "CURRENT"
        if prev is not None and prev.id != version.id \
                and prev.status in ("CURRENT", "STALE"):
            prev.status = "SUPERSEDED"
            for older in db.query(TimelineVersion).filter(
                    TimelineVersion.case_id == case_id,
                    TimelineVersion.id != version.id,
                    TimelineVersion.status.in_(("CURRENT", "STALE"))).all():
                older.status = "SUPERSEDED"
        db.commit()
        return {"status": "CURRENT", "version_id": version.id,
                "version_number": version.version_number, "reused": False,
                "events": version.event_count, "conflicts": version.conflict_count}
    except Exception as exc:
        db.rollback()
        fail = db.query(TimelineVersion).filter_by(id=version.id).first()
        if fail is None:
            fail = TimelineVersion(organization_id=org_id, case_id=case_id,
                                   version_number=next_no, status="FAILED",
                                   run_ids=run_ids, created_by=requested_by,
                                   error_message=f"{type(exc).__name__}: {str(exc)[:500]}")
            db.add(fail)
        else:
            fail.status = "FAILED"
            fail.error_message = f"{type(exc).__name__}: {str(exc)[:500]}"
        db.commit()
        raise
