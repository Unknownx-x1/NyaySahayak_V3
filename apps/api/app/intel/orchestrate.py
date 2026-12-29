"""Extraction orchestration: rules baseline + optional LLM pass + provenance validation.

Every persisted item carries document_id, page_number snapshot, verbatim quote_text,
extraction_method, extraction_run_id and confidence. Quotes that cannot be located in
the cited page are persisted as NEEDS_CLARIFICATION, never silently accepted.
"""
from datetime import UTC, datetime

from app.db.models import (
    ContradictionCandidate,
    Document,
    DocumentClassification,
    EntityMention,
    EvidenceReference,
    ExtractedClaim,
    ExtractedEntity,
    ExtractedEvent,
    ExtractedFact,
    ExtractionRun,
    FinancialRecord,
    LegalReference,
)
from app.intel import rules
from app.intel.providers import LLMUnavailable, build_prompt, get_llm_provider, parse_extraction
from app.intel.rules import ENGINE as RULES_ENGINE
from app.intel.rules import normalize_ws

SUPERSEDE_AFTER_MIN = 30

_RUN_ITEM_MODELS = (
    DocumentClassification, ExtractedEntity, EntityMention, ExtractedFact,
    ExtractedClaim, ExtractedEvent, LegalReference, EvidenceReference,
    FinancialRecord, ContradictionCandidate,
)


def clear_run_items(db, run_id: str) -> int:
    """Delete every item row keyed to an extraction run. Makes re-execution under
    the same run idempotent: a retry never duplicates items and never collides
    with per-run unique constraints (e.g. DocumentClassification)."""
    total = 0
    for model in _RUN_ITEM_MODELS:
        total += db.query(model).filter_by(extraction_run_id=run_id).delete(synchronize_session=False)
    return total


def _now():
    return datetime.now(UTC)


def broker_up() -> bool:
    """Fast broker liveness probe shared by queueing paths."""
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


def validate_quote(pages_by_no: dict[int, str], page_number, quote: str):
    """Returns (ok, char_start|None). ok=False when the page is missing or the quote
    is not a verbatim substring of it."""
    text = pages_by_no.get(page_number)
    if text is None or not quote:
        return False, None
    ntext, nquote = normalize_ws(text), normalize_ws(quote)
    if not nquote or nquote not in ntext:
        return False, None
    start = text.find(quote.strip()[:60])
    return True, (start if start >= 0 else None)


def _chunk_pages(pages: list[tuple[int, str]], max_chars: int):
    chunk, size = [], 0
    for p in pages:
        if chunk and size + len(p[1]) > max_chars:
            yield chunk
            chunk, size = [], 0
        chunk.append(p)
        size += len(p[1])
    if chunk:
        yield chunk


def _begin_run(db, doc: Document, requested_by: str | None, engine: str):
    stale = db.query(ExtractionRun).filter_by(document_id=doc.id, status="RUNNING").all()
    for r in stale:
        age_min = (_now() - (r.started_at or r.created_at)).total_seconds() / 60 if r.started_at or r.created_at else 999
        if age_min > SUPERSEDE_AFTER_MIN:
            r.status = "FAILED"
            r.error_message = "Superseded by a newer extraction request."
            r.completed_at = _now()
    active = db.query(ExtractionRun).filter_by(document_id=doc.id, status="RUNNING").count()
    if active:
        from app.core.errors import AppError
        raise AppError("conflict", "Extraction already running for this document.", 409)
    run = ExtractionRun(organization_id=doc.organization_id, case_id=doc.case_id, document_id=doc.id,
                        requested_by=requested_by, engine=engine, status="RUNNING", started_at=_now(), stats={})
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _persist(db, model_cls, run, doc, page_no, quote, method, conf, review, seen: set, dedupe_key: str, **fields):
    key = (model_cls.__tablename__, doc.id, page_no, dedupe_key)
    if dedupe_key and key in seen:
        return None
    seen.add(key)
    row = model_cls(organization_id=doc.organization_id, case_id=doc.case_id, document_id=doc.id,
                    extraction_run_id=run.id, page_number=page_no, quote_text=(quote or "")[:4000],
                    extraction_method=method, confidence=max(0.0, min(1.0, float(conf or 0.5))),
                    review_status=review, **fields)
    db.add(row)
    return row


def run_extraction(document_id: str, db=None, requested_by: str | None = None, run=None) -> dict:
    """Full pipeline for one document. Pass db explicitly in tests; workers use SessionLocal.
    Pass an existing QUEUED run (from queue_extraction) to execute under it instead of opening a new one."""
    from app.db.session import SessionLocal
    own = db is None
    if own:
        db = SessionLocal()
    try:
        from app.core.config import get_settings
        s = get_settings()
        doc = db.get(Document, document_id)
        if not doc:
            return {"status": "missing"}
        if doc.processing_status not in ("COMPLETED", "PARTIALLY_COMPLETED"):
            return {"status": "rejected", "reason": "Document text is not processed yet."}
        pages = [(p.page_number, p.extracted_text or "") for p in
                 sorted(doc.pages, key=lambda p: p.page_number)
                 if p.processing_status == "COMPLETED" and (p.extracted_text or "").strip()]
        max_pages = int(getattr(s, "intel_max_pages_per_doc", 100) or 100)
        truncated = len(pages) > max_pages
        pages = pages[:max_pages]
        if not pages:
            run = _begin_run(db, doc, requested_by, RULES_ENGINE)
            run.status = "FAILED"
            run.error_message = "No extracted page text available."
            run.completed_at = _now()
            db.commit()
            return {"status": "FAILED", "run_id": run.id}

        provider, engine_label = None, RULES_ENGINE
        llm_note = ""
        try:
            provider, engine_label = get_llm_provider()
        except LLMUnavailable as e:
            llm_note = str(e)  # honest rules-only run; never fake LLM output

        if run is None:
            run = _begin_run(db, doc, requested_by, engine_label)
        else:
            # Re-execution under an existing run (retry or manual rerun): drop
            # items a previous attempt may have committed before failing, so the
            # run holds exactly one attempt's output.
            clear_run_items(db, run.id)
            run.status = "RUNNING"
            run.started_at = _now()
            run.engine = engine_label
            db.commit()
        pages_by_no = {n: t for n, t in pages}
        full_text = "\n".join(t for _, t in pages)
        seen: set = set()
        stats = {"pages": len(pages), "truncated": truncated, "llm_note": llm_note,
                 "rules_items": 0, "llm_items": 0, "llm_failed_chunks": 0, "contradictions": 0}
        model = rules.classify_document(doc.original_filename, doc.document_category, full_text)
        first_page_no, first_page_text = pages[0]
        _persist(db, DocumentClassification, run, doc, first_page_no, first_page_text[:500], model["method"],
                 model["confidence"], "PENDING_REVIEW", seen, f"class:{model['predicted_type']}",
                 predicted_type=model["predicted_type"], user_category=doc.document_category or "",
                 rationale=model["rationale"])
        stats["rules_items"] += 1
        doc_type = model["predicted_type"]

        entities, mentions = rules.extract_entities(pages)
        ent_names = [e["normalized_name"] for e in entities]
        for e in entities:
            row = _persist(db, ExtractedEntity, run, doc, None, "", RULES_ENGINE, e["confidence"], "PENDING_REVIEW",
                           seen, f"ent:{e['normalized_name']}", name_as_written=e["name_as_written"],
                           normalized_name=e["normalized_name"], category=e["category"], roles=e["roles"], aliases=e["aliases"])
            stats["rules_items"] += 1 if row else 0
        ent_ids = {e["normalized_name"]: None for e in entities}
        db.flush()
        for e in db.query(ExtractedEntity).filter_by(extraction_run_id=run.id).all():
            ent_ids[e.normalized_name] = e.id
        for m in mentions:
            eid = ent_ids.get(m["normalized_name"])
            if eid:
                ok, start = validate_quote(pages_by_no, m["page_number"], m["quote_text"])
                db.add(EntityMention(entity_id=eid, extraction_run_id=run.id, page_number=m["page_number"],
                                     quote_text=m["quote_text"][:1000],
                                     char_start=start, char_end=(start + len(m["quote_text"]) if start is not None else None)))

        def link_entities(text: str) -> list[str]:
            low = text.lower()
            return [n for n in ent_names if len(n) > 3 and n in low][:5]

        for f in rules.extract_facts(pages, doc_type):
            ok, start = validate_quote(pages_by_no, f["page_number"], f["statement_text"])
            review = "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION"
            note = "" if ok else "[auto] quote not located verbatim on cited page"
            row = _persist(db, ExtractedFact, run, doc, f["page_number"], f["statement_text"], RULES_ENGINE,
                           f["confidence"] if ok else f["confidence"] * 0.5, review, seen,
                           f"fact:{f['normalized_text'][:300]}", statement_text=f["statement_text"][:4000],
                           normalized_text=f["normalized_text"][:4000], fact_category=f["fact_category"],
                           epistemic=f["epistemic"], attributed_to=f["attributed_to"],
                           entities=link_entities(f["statement_text"]))
            if row and note:
                row.reviewer_note = note
            stats["rules_items"] += 1 if row else 0

        claimant = next((e for e in ent_names if e), "")
        for c in rules.extract_claims(pages, doc_type, claimant_hint=claimant):
            ok, _ = validate_quote(pages_by_no, c["page_number"], c["description"][:500])
            _persist(db, ExtractedClaim, run, doc, c["page_number"], (c["supporting_quotes"] or [""])[0],
                     RULES_ENGINE, c["confidence"] if ok else 0.3,
                     "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION", seen,
                     f"claim:{c['claim_kind']}:{normalize_ws(c['description'])[:200].lower()}", title=c["title"],
                     description=c["description"], claimant=c["claimant"], opposing_party=c["opposing_party"],
                     claim_kind=c["claim_kind"], relief_requested=c["relief_requested"],
                     supporting_quotes=c["supporting_quotes"])
            stats["rules_items"] += 1

        for ev in rules.extract_events(pages):
            ok, _ = validate_quote(pages_by_no, ev["page_number"], ev["description"][:500])
            norm = ev["normalized_date"] or None
            _persist(db, ExtractedEvent, run, doc, ev["page_number"], ev["description"][:1000], RULES_ENGINE,
                     ev["confidence"] if ok else 0.3, "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION", seen,
                     f"event:{normalize_ws(ev['description'])[:200].lower()}", description=ev["description"],
                     event_category=ev["event_category"], date_as_written=ev["date_as_written"],
                     normalized_date=norm, date_precision=ev["date_precision"], entities=link_entities(ev["description"]))
            stats["rules_items"] += 1

        for r_ in rules.extract_provisions(pages):
            ok, _ = validate_quote(pages_by_no, r_["page_number"], r_["exact_text"][:500])
            _persist(db, LegalReference, run, doc, r_["page_number"], r_["exact_text"][:1000], RULES_ENGINE,
                     r_["confidence"] if ok else 0.3, "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION", seen,
                     f"law:{normalize_ws(r_['act_name'] + ' ' + r_['provision'] + ' ' + r_['article_rule'] + ' ' + r_['case_name'] + ' ' + r_['citation_string'])[:200].lower()}",
                     act_name=r_["act_name"], provision=r_["provision"], subsection=r_["subsection"],
                     article_rule=r_["article_rule"], court_name=r_["court_name"], case_name=r_["case_name"],
                     citation_string=r_["citation_string"], exact_text=r_["exact_text"])
            stats["rules_items"] += 1

        for evr in rules.extract_evidence(pages):
            ok, _ = validate_quote(pages_by_no, evr["page_number"], evr["description"][:500])
            _persist(db, EvidenceReference, run, doc, evr["page_number"], evr["description"][:1000], RULES_ENGINE,
                     evr["confidence"] if ok else 0.3, "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION", seen,
                     f"ev:{normalize_ws(evr['exhibit_ref'] + ' ' + evr['description'])[:200].lower()}",
                     description=evr["description"], evidence_type=evr["evidence_type"], exhibit_ref=evr["exhibit_ref"],
                     related_party=evr["related_party"], evidence_presence=evr["evidence_presence"])
            stats["rules_items"] += 1

        for fr in rules.extract_financials(pages):
            ok, _ = validate_quote(pages_by_no, fr["page_number"], fr["sentence"])
            _persist(db, FinancialRecord, run, doc, fr["page_number"], fr["sentence"], RULES_ENGINE,
                     fr["confidence"] if ok else 0.3, "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION", seen,
                     f"fin:{normalize_ws(fr['amount_text']).lower()}", amount_text=fr["amount_text"], currency="INR",
                     amount_value=fr["amount_value"], fin_category=fr["fin_category"], payer=fr["payer"],
                     payee=fr["payee"], date_text=fr["date_text"], payment_status=fr["payment_status"])
            stats["rules_items"] += 1
        db.flush()

        if provider is not None:
            max_chars = int(getattr(s, "intel_max_chars_per_call", 12000) or 12000)
            for chunk in _chunk_pages(pages, max_chars):
                try:
                    parsed = parse_extraction(provider.complete(build_prompt(chunk)))
                except Exception as e:
                    stats["llm_failed_chunks"] += 1
                    stats.setdefault("llm_errors", []).append(f"{type(e).__name__}: {str(e)[:200]}")
                    continue
                stats["llm_items"] += _persist_llm(db, run, doc, pages_by_no, engine_label, parsed, seen)

        stats["contradictions"] = _persist_contradictions(db, run, doc, case_id=doc.case_id)
        db.flush()

        from app.core.deps import audit
        run.stats = stats
        if stats["llm_failed_chunks"]:
            run.status = "PARTIAL"
            run.error_message = f"{stats['llm_failed_chunks']} LLM chunk(s) failed; rules output intact."
        else:
            run.status = "COMPLETED"
        run.completed_at = _now()
        audit(db, requested_by or doc.uploaded_by, "intelligence.extraction.completed", org_id=doc.organization_id,
              case_id=doc.case_id, detail={"document_id": doc.id, "run_id": run.id, "engine": engine_label,
                                           "rules_items": stats["rules_items"], "llm_items": stats["llm_items"]})
        try:
            from app.graph.build import mark_stale as _mark_graph_stale
            _mark_graph_stale(db, doc.case_id)
            from app.evidence.mapping import mark_evidence_stale as _mark_evidence_stale
            _mark_evidence_stale(db, doc.case_id)
            from app.evidence.timeline import mark_timeline_stale as _mark_timeline_stale
            _mark_timeline_stale(db, doc.case_id)
        except Exception:
            pass  # downstream staleness must never fail extraction
        db.commit()
        return {"status": run.status, "run_id": run.id, "engine": engine_label, "stats": stats}
    except Exception as e:
        try:
            if run is not None and run.status == "RUNNING":
                run.status = "FAILED"
                run.error_message = f"{type(e).__name__}: {str(e)[:500]}"
                run.completed_at = _now()
                db.commit()
        except Exception as mark_err:
            import logging
            logging.getLogger(__name__).warning("could not mark run failed: %s", mark_err)
        raise
    finally:
        if own:
            db.close()


def _persist_llm(db, run, doc, pages_by_no, method, parsed, seen: set) -> int:
    n = 0

    def put(model_cls, item, review_ok_fields: dict, dedupe: str, flag_reason: str = ""):
        nonlocal n
        ok, _ = validate_quote(pages_by_no, item.page_number, item.quote)
        review = "PENDING_REVIEW" if ok else "NEEDS_CLARIFICATION"
        row = _persist(db, model_cls, run, doc, item.page_number, item.quote, method,
                       item.confidence if ok else item.confidence * 0.5, review, seen, dedupe, **review_ok_fields)
        if row:
            n += 1
            if not ok:
                row.reviewer_note = f"[auto] {flag_reason or 'quote not located verbatim on cited page'}"

    for e in parsed.entities[:50]:
        put(ExtractedEntity, e, {"name_as_written": e.name[:300], "normalized_name": rules.normalize_name(e.name),
                                 "category": e.category[:40], "roles": e.roles[:5], "aliases": []},
            f"llm-ent:{rules.normalize_name(e.name)}")
    for f in parsed.facts[:100]:
        put(ExtractedFact, f, {"statement_text": f.statement[:4000],
                               "normalized_text": normalize_ws(f.statement).lower()[:4000],
                               "fact_category": "other", "epistemic": f.epistemic, "attributed_to": f.attributed_to[:300],
                               "entities": []}, f"llm-fact:{normalize_ws(f.statement)[:300].lower()}")
    for c in parsed.claims[:30]:
        put(ExtractedClaim, c, {"title": c.title[:300], "description": c.description[:4000], "claimant": c.claimant[:300],
                                "opposing_party": c.opposing_party[:300],
                                "claim_kind": c.claim_kind if c.claim_kind in
                                ("main", "counterclaim", "defence", "procedural", "relief", "alternative") else "main",
                                "relief_requested": c.relief_requested[:4000], "supporting_quotes": [c.quote[:500]]},
            f"llm-claim:{normalize_ws(c.title + c.description)[:200].lower()}")
    for ev in parsed.events[:100]:
        put(ExtractedEvent, ev, {"description": (ev.description or ev.quote)[:4000],
                                 "event_category": "other", "date_as_written": ev.date_as_written[:200],
                                 "normalized_date": (ev.normalized_date or None),
                                 "date_precision": ev.date_precision
                                 if ev.date_precision in ("exact", "month", "year", "range", "relative", "unknown")
                                 else "unknown", "entities": []},
            f"llm-ev:{normalize_ws(ev.description or ev.quote)[:200].lower()}")
    for r_ in parsed.legal_references[:100]:
        put(LegalReference, r_, {"act_name": r_.act_name[:300], "provision": r_.provision[:200],
                                  "subsection": r_.subsection[:200], "article_rule": r_.article_rule[:200],
                                  "court_name": "", "case_name": r_.case_name[:300],
                                  "citation_string": r_.citation_string[:300],
                                  "exact_text": (r_.exact_text or r_.quote)[:4000]},
            f"llm-law:{normalize_ws(r_.act_name + r_.provision + r_.article_rule + r_.citation_string)[:200].lower()}")
    for evr in parsed.evidence[:100]:
        put(EvidenceReference, evr, {"description": (evr.description or evr.quote)[:4000],
                                     "evidence_type": evr.evidence_type[:50], "exhibit_ref": evr.exhibit_ref[:100],
                                     "related_party": evr.related_party[:300], "evidence_presence": "unclear"},
            f"llm-evr:{normalize_ws(evr.description or evr.quote)[:200].lower()}")
    for fr in parsed.financials[:100]:
        try:
            val = None if fr.amount_value is None else float(fr.amount_value)
        except (TypeError, ValueError):
            val = None
        put(FinancialRecord, fr, {"amount_text": (fr.amount_text or fr.quote)[:300], "currency": "INR",
                                  "amount_value": val, "fin_category": fr.fin_category[:40],
                                  "payer": fr.payer[:300], "payee": fr.payee[:300], "date_text": "",
                                  "payment_status": fr.payment_status
                                  if fr.payment_status in ("paid", "due", "unknown") else "unknown"},
            f"llm-fin:{normalize_ws(fr.amount_text or fr.quote)[:200].lower()}")
    return n


def _persist_contradictions(db, run, doc, case_id: str) -> int:
    """Compare this run's items against latest items of sibling documents in the same case."""
    from app.db.models import ExtractedEvent, ExtractedFact, FinancialRecord
    latest_runs = [r.id for r in db.query(ExtractionRun).filter(
        ExtractionRun.case_id == case_id, ExtractionRun.status.in_(("COMPLETED", "PARTIAL"))).all()]
    if run.id not in latest_runs:
        latest_runs.append(run.id)  # include this run's own freshly extracted items (autoflushed on query)
    if not latest_runs:
        return 0
    facts = db.query(ExtractedFact).filter(ExtractedFact.extraction_run_id.in_(latest_runs)).all()
    fins = db.query(FinancialRecord).filter(FinancialRecord.extraction_run_id.in_(latest_runs)).all()
    events = db.query(ExtractedEvent).filter(ExtractedEvent.extraction_run_id.in_(latest_runs)).all()
    items = [{"kind": "fact", "document_id": f.document_id, "page_number": f.page_number,
              "statement_text": f.statement_text, "epistemic": f.epistemic} for f in facts]
    items += [{"kind": "financial", "document_id": f.document_id, "page_number": f.page_number,
               "amount_text": f.amount_text, "amount_value": f.amount_value, "context": f.quote_text} for f in fins]
    items += [{"kind": "event", "document_id": e.document_id, "page_number": e.page_number,
               "description": e.description, "normalized_date": e.normalized_date} for e in events]
    cands = rules.find_contradictions(items)
    seen: set = set()
    n = 0
    for c in cands:
        # Candidates span two documents, so the generic page/quote columns stay empty;
        # both sides are fully referenced via statement_a/page_a + statement_b/page_b.
        row = _persist(db, ContradictionCandidate, run, doc, None, "",
                       run.engine, c["confidence"], "PENDING_REVIEW", seen,
                       f"contra:{c['document_a_id']}:{c['document_b_id']}:{normalize_ws(c['reason'])[:80].lower()}",
                       statement_a=c["statement_a"], document_a_id=c["document_a_id"], page_a=c["page_a"],
                       statement_b=c["statement_b"], document_b_id=c["document_b_id"], page_b=c["page_b"],
                       reason=c["reason"])
        if row:
            n += 1
    return n


def queue_extraction(doc: Document, db, requested_by: str | None):
    """Create a QUEUED run and dispatch the celery task when the broker is reachable."""
    from app.core.deps import audit
    run = ExtractionRun(organization_id=doc.organization_id, case_id=doc.case_id, document_id=doc.id,
                        requested_by=requested_by, engine="pending", status="QUEUED", stats={})
    db.add(run)
    audit(db, requested_by or doc.uploaded_by, "intelligence.extraction.requested", org_id=doc.organization_id,
          case_id=doc.case_id, detail={"document_id": doc.id, "run_id": run.id})
    db.commit()
    db.refresh(run)
    if not broker_up():
        return run  # worker/retry will pick it up later; never silently processed inline
    try:
        from app.worker import celery_app
        res = celery_app.send_task("extract_intelligence", args=[run.id])
        run.task_id = getattr(res, "id", "") or ""
        db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("celery publish failed, extraction stays QUEUED: %s", e)
    return run
