"""Six-dimension verification orchestrator.

Pipeline: parse → resolve → freeze snapshot → six dimensions → aggregate →
persist → version. Each dimension runs independently: a failure records an
UNABLE_TO_VERIFY outcome for that dimension and never erases the others.
Reruns append new rows under a new version; history is immutable.

Overall-status aggregation rules (no averaging, no hidden failures):
- INSUFFICIENT_SOURCE: authority not found in the available corpus (NOT_FOUND
  never means fabricated), or proposition has nothing to assess against.
- AMBIGUOUS: several authorities match and none was selected automatically.
- SOURCE_UNAVAILABLE: existence/source/traceability could not reach the source.
- FAILED_VERIFICATION: material identity mismatch, material quotation
  mismatch, or the authority does not support / contradicts the proposition.
- PENDING_REVIEW: a dimension needs a human (or its check errored) and
  nothing above fired.
- PARTIALLY_VERIFIED: partial quotation/proposition support, partial
  traceability, or a secondary (non-authoritative) source.
- VERIFIED_WITH_LIMITATIONS: every evaluated dimension passes, but the check
  is fixture-backed (fixtures are never presented as live authorities).
- VERIFIED: existence + identity + authoritative source + exact (or
  not-supplied) quotation + supporting (or not-supplied) proposition +
  full traceability. Never implies the argument will succeed in court.
"""
from datetime import UTC, datetime

from app.citation import proposition as PROP
from app.citation import quote as Q


def _now():
    return datetime.now(UTC)


def _row(db, check_id, item_id, version, dimension, outcome, explanation,
         evidence=None, confidence=None, method="", provider=""):
    from app.db.models import CitationDimensionResult
    r = CitationDimensionResult(
        check_id=check_id, item_id=item_id, version_number=version,
        dimension=dimension, outcome=outcome, explanation=explanation,
        evidence=evidence or {}, confidence=confidence, method=method,
        provider=provider, verified_at=_now())
    db.add(r)
    return r


# ------------------------------------------------------------- dimensions ---

def dim_existence(db, check_id, item_id, version, resolution) -> dict:
    status = resolution.get("status")
    if status == "resolved":
        sel = resolution["selected"]["card"]
        return {"outcome": "VERIFIED", "confidence": 0.9, "method": "corpus-exact",
                "explanation": (f"Authority identified in the corpus: "
                                f"{sel.get('case_title') or sel.get('title')}."),
                "evidence": {"authority": sel,
                             "candidates": len(resolution.get("candidates", []))}}
    if status == "ambiguous":
        return {"outcome": "AMBIGUOUS", "confidence": 0.5, "method": "corpus-multi",
                "explanation": ("Several ingested authorities match; none selected "
                                "automatically. Choose the intended authority."),
                "evidence": {"candidates": [c["card"] for c in resolution["candidates"]]}}
    return {"outcome": "NOT_FOUND", "confidence": 0.7, "method": "corpus-search",
            "explanation": ("No matching authority in the available corpus. The authority "
                            "may be genuine but un-ingested — NOT_FOUND is not a "
                            "fabrication finding."),
            "evidence": {"candidates": []}}


def dim_identity(db, check_id, item_id, version, parsed, resolution, kind) -> tuple[dict, list[dict]]:
    if resolution.get("status") != "resolved":
        return ({"outcome": "NOT_EVALUATED", "confidence": 1.0, "method": "skipped",
                 "explanation": "No resolved authority to compare identity against.",
                 "evidence": {}}, [])
    card = resolution["selected"]["card"]
    if kind == "judgment":
        fields: list = [("case_title", "case_title"), ("court", "court"),
                        ("year", "judgment_date"), ("case_number", "case_number"),
                        ("judgment_date", "judgment_date")]
    else:
        fields = [("statute_title", "title"), ("act_number", "act_number"),
                  ("section", "section")]
    mismatches, oks = [], []
    for supplied_field, card_field in fields:
        want = (parsed.get(supplied_field) or "").strip()
        if not want:
            continue
        got = str(card.get(card_field) or "")
        if card_field == "judgment_date":
            match = want in got
        else:
            match = want.lower() == got.lower()
        if match:
            oks.append(supplied_field)
        else:
            mismatches.append({"field": supplied_field, "supplied": want,
                               "retrieved": got, "kind": "mismatch"})
    # the generic citation string matches if it matches EITHER recorded
    # citation — a supplied INSC number is not a mismatch merely because the
    # reported citation differs.
    want_cit = (parsed.get("citation") or "").strip()
    if want_cit and kind == "judgment" and not (
            parsed.get("neutral_citation") or parsed.get("reported_citation")):
        hay = " ".join([card.get("neutral_citation") or "",
                        card.get("reported_citation") or ""]).lower()
        if want_cit.lower() in hay or hay in want_cit.lower():
            oks.append("citation")
        else:
            mismatches.append({"field": "citation", "supplied": want_cit,
                               "retrieved": " / ".join(
                                   c for c in [card.get("neutral_citation"),
                                               card.get("reported_citation")] if c),
                               "kind": "mismatch"})
    for explicit in ("neutral_citation", "reported_citation"):
        want = (parsed.get(explicit) or "").strip()
        if not want:
            continue
        got = str(card.get(explicit) or "")
        if want.lower() in got.lower() or got.lower() in want.lower():
            oks.append(explicit)
        else:
            mismatches.append({"field": explicit, "supplied": want,
                               "retrieved": got, "kind": "mismatch"})
    if mismatches:
        return ({"outcome": "MISMATCH_FOUND", "confidence": 0.85,
                 "method": "field-compare",
                 "explanation": (f"{len(mismatches)} supplied field(s) differ from the "
                                 "retrieved authority; the citation was NOT silently replaced. "
                                 "A suggested correction is shown with its source."),
                 "evidence": {"matched_fields": oks,
                              "suggested_correction": card,
                              "correction_source": "retrieved corpus record"}},
                mismatches)
    return ({"outcome": "MATCHED", "confidence": 0.9, "method": "field-compare",
             "explanation": "All supplied identity fields agree with the retrieved authority.",
             "evidence": {"matched_fields": oks or ["no supplied fields to compare"],
                          "authority": card}}, [])


def dim_source(snapshot: dict) -> dict:
    src = (snapshot or {}).get("source", {}) or {}
    auth = (snapshot or {}).get("authority", {}) or {}
    if not auth:
        return {"outcome": "SOURCE_UNAVAILABLE", "confidence": 1.0, "method": "provenance",
                "explanation": "No authority record was frozen, so provenance cannot be assessed.",
                "evidence": {}}
    if auth.get("is_fixture"):
        return {"outcome": "FIXTURE_LABELLED", "confidence": 1.0, "method": "provenance",
                "explanation": ("Development fixture: labelled synthetic test data, "
                                "never a legal authority."),
                "evidence": {"source": src, "record_id": auth.get("id"),
                             "checksum": (snapshot or {}).get("checksum", "")}}
    if src.get("official"):
        return {"outcome": "AUTHORITATIVE", "confidence": 0.9, "method": "provenance",
                "explanation": (f"Official source: {src.get('name')}. Reachability is not "
                                "conflated with authority — this is the issuing source."),
                "evidence": {"source": src, "record_id": auth.get("id"),
                             "checksum": (snapshot or {}).get("checksum", "")}}
    if src.get("category") in ("commercial", "repository") or not src:
        return {"outcome": "SECONDARY_SOURCE", "confidence": 0.6, "method": "provenance",
                "explanation": ("Non-official or discovery-only source: useful for finding, "
                                "not the original authority. Verify against the original."),
                "evidence": {"source": src, "record_id": auth.get("id")}}
    return {"outcome": "UNVERIFIED_SOURCE", "confidence": 0.5, "method": "provenance",
            "explanation": "Source provenance is incomplete; authority not established.",
            "evidence": {"source": src, "record_id": auth.get("id")}}


def dim_quotation(supplied: str, snapshot: dict, parsed: dict) -> dict:
    if not (supplied or "").strip():
        return {"outcome": "NOT_APPLICABLE", "confidence": 1.0, "method": "skipped",
                "explanation": "No quotation was supplied for comparison.",
                "evidence": {}}
    passages = (snapshot.get("paragraphs")
                or [{"para_text": p.get("provision_text", ""),
                     "id": p.get("id", ""), "para_number": p.get("section_number")}
                    for p in snapshot.get("provisions", [])])
    if not passages:
        return {"outcome": "UNABLE_TO_VERIFY", "confidence": 0.5, "method": "quote-compare",
                "explanation": "No retrievable original text is available for comparison.",
                "evidence": {}}
    best = Q.best_passage(supplied, passages)
    if best is None:
        return {"outcome": "NOT_FOUND", "confidence": 0.7, "method": "quote-compare",
                "explanation": ("The supplied quotation resembles no retrieved passage. "
                                "It may come from an un-ingested part of the authority."),
                "evidence": {"passages_searched": len(passages)}}
    c = best["comparison"]
    p = best["passage"]
    evidence = {"comparison_tier": c["tier"], "coverage": c["coverage"],
                "diffs": c["diffs"][:20], "material_changes": c["material_changes"],
                "retrieved_passage": (p.get("para_text", "") or "")[:2000],
                "paragraph_id": p.get("id", ""),
                "para_number": p.get("para_number"),
                "source_page": p.get("source_page")}
    if c["outcome"] == "EXACT_MATCH":
        return {"outcome": "EXACT_MATCH", "confidence": 0.95, "method": "quote-compare",
                "explanation": f"Quotation matches the original ({c['tier']}). "
                               "Exact wording does not prove the proposition.",
                "evidence": evidence}
    if c["outcome"] == "PARTIAL_MATCH":
        return {"outcome": "PARTIAL_MATCH", "confidence": 0.7, "method": "quote-compare",
                "explanation": ("Partial quotation: wording overlaps but the full passage "
                                "differs. Check omitted context before relying on it."),
                "evidence": evidence}
    return {"outcome": "MISMATCH", "confidence": 0.85, "method": "quote-compare",
            "explanation": ("The supplied quotation does not match the retrieved passage. "
                            "Differences are shown; the original was not rewritten."),
            "evidence": evidence}


def dim_proposition(supplied: str, snapshot: dict) -> tuple[dict, dict | None]:
    passages = (snapshot.get("paragraphs")
                or [{"para_text": p.get("provision_text", ""),
                     "id": p.get("id", ""), "para_number": p.get("section_number")}
                    for p in snapshot.get("provisions", [])])
    if not (supplied or "").strip():
        out = {"outcome": "NOT_APPLICABLE", "confidence": 1.0, "method": "skipped",
               "explanation": "No legal proposition was supplied for assessment.",
               "evidence": {}}
        return out, None
    if not passages:
        out = {"outcome": "INSUFFICIENT_SOURCE", "confidence": 0.8,
               "method": "proposition-assess",
               "explanation": "No retrieved passages exist to assess the proposition against.",
               "evidence": {}}
        return out, {"assessment": "INSUFFICIENT_SOURCE", "reasoning": out["explanation"],
                     "supporting": [], "contradicting": [], "qualifications": [],
                     "origin_label": "", "confidence": 0.8,
                     "engine": "deterministic_v1"}
    verdict = PROP.assess(supplied, passages)
    supporting = verdict.get("supporting") or []
    origin = verdict.get("origin_label") or (
        supporting[0].get("origin") if supporting and isinstance(supporting[0], dict) else "")
    out = {"outcome": verdict["assessment"], "confidence": verdict.get("confidence"),
           "method": verdict.get("method", "proposition-assess"),
           "provider": verdict.get("engine", ""),
           "explanation": verdict.get("reasoning", ""),
           "evidence": {"supporting": supporting,
                        "contradicting": verdict.get("contradicting") or [],
                        "qualifications": verdict.get("qualifications") or [],
                        "origin_label": origin,
                        "ai_assisted": "llm" in str(verdict.get("engine", ""))}}
    record = {"assessment": verdict["assessment"], "reasoning": verdict.get("reasoning", ""),
              "supporting_passages": supporting,
              "contradicting_passages": verdict.get("contradicting") or [],
              "qualifications": verdict.get("qualifications") or [],
              "origin_label": origin, "confidence": verdict.get("confidence"),
              "method": verdict.get("method", "")}
    return out, record


def dim_traceability(parsed: dict, resolution: dict, snapshot: dict) -> dict:
    if resolution.get("status") != "resolved":
        return {"outcome": "NOT_TRACEABLE", "confidence": 0.8, "method": "trace-check",
                "explanation": "No resolved authority, so no path to an original exists.",
                "evidence": {}}
    card = resolution["selected"]["card"]
    url = card.get("source_url") or card.get("official_source_url") or ""
    want_para = (parsed.get("paragraph_ref") or "").strip()
    paras = (snapshot.get("paragraphs") or [])
    if want_para:
        hit = next((p for p in paras
                    if str(p.get("para_number") or "") == want_para), None)
        if hit is None:
            return {"outcome": "PARTIALLY_TRACEABLE", "confidence": 0.6,
                    "method": "trace-check",
                    "explanation": (f"Authority resolves, but paragraph {want_para} was not "
                                    "found — paragraph numbers are never invented. Locate it "
                                    "via the source link."),
                    "evidence": {"authority_id": card.get("id"), "source_url": url,
                                 "paragraphs_available": [p.get("para_number") for p in paras]}}
        return {"outcome": "FULLY_TRACEABLE", "confidence": 0.9, "method": "trace-check",
                "explanation": "Authority, paragraph and source path all resolve.",
                "evidence": {"authority_id": card.get("id"),
                             "paragraph_id": hit.get("id"),
                             "para_number": hit.get("para_number"),
                             "source_url": url}}
    if url:
        return {"outcome": "SOURCE_LINK_ONLY", "confidence": 0.6, "method": "trace-check",
                "explanation": ("Authority resolves to a source link, but no paragraph "
                                "reference pins the exact passage."),
                "evidence": {"authority_id": card.get("id"), "source_url": url}}
    return {"outcome": "PARTIALLY_TRACEABLE", "confidence": 0.5, "method": "trace-check",
            "explanation": "Authority resolves but no source link or paragraph is on record.",
            "evidence": {"authority_id": card.get("id")}}


# ------------------------------------------------------------- aggregation ---

def aggregate(outcomes: dict[str, str], fixture_backed: bool) -> str:
    g = outcomes.get
    prop_fail = g("PROPOSITION") in ("DOES_NOT_SUPPORT", "CONTRADICTS")
    if g("EXISTENCE") == "NOT_FOUND":
        return "INSUFFICIENT_SOURCE"
    if g("EXISTENCE") == "AMBIGUOUS":
        return "AMBIGUOUS"
    if g("EXISTENCE") == "SOURCE_UNAVAILABLE" or g("SOURCE") == "SOURCE_UNAVAILABLE" \
            or g("TRACEABILITY") == "SOURCE_UNAVAILABLE":
        return "SOURCE_UNAVAILABLE"
    if g("PROPOSITION") == "INSUFFICIENT_SOURCE":
        return "INSUFFICIENT_SOURCE"
    if g("IDENTITY") == "MISMATCH_FOUND" or g("QUOTATION") == "MISMATCH" or prop_fail:
        return "FAILED_VERIFICATION"
    if "REQUIRES_HUMAN_REVIEW" in outcomes.values() or "UNABLE_TO_VERIFY" in outcomes.values():
        return "PENDING_REVIEW"
    if (g("QUOTATION") == "PARTIAL_MATCH"
            or g("PROPOSITION") in ("PARTIALLY_SUPPORTS", "CONTEXT_DEPENDENT")
            or g("TRACEABILITY") in ("PARTIALLY_TRACEABLE", "SOURCE_LINK_ONLY")
            or g("SOURCE") == "SECONDARY_SOURCE"):
        return "PARTIALLY_VERIFIED"
    if fixture_backed or g("SOURCE") == "FIXTURE_LABELLED":
        return "VERIFIED_WITH_LIMITATIONS"
    return "VERIFIED"


# ------------------------------------------------------------- orchestration ---

def _persist_mismatches(db, check_id, item_id, version, mismatches):
    from app.db.models import CitationMismatch
    for m in mismatches:
        db.add(CitationMismatch(check_id=check_id, item_id=item_id,
                                version_number=version, dimension="IDENTITY",
                                field=m.get("field", ""),
                                supplied=str(m.get("supplied", ""))[:2000],
                                retrieved=str(m.get("retrieved", ""))[:2000],
                                kind=m.get("kind", "mismatch")))


def _persist_assessment(db, check_id, item_id, version, record):
    if not record:
        return
    from app.db.models import CitationPropositionAssessment
    db.add(CitationPropositionAssessment(
        check_id=check_id, item_id=item_id, version_number=version,
        assessment=record.get("assessment", ""),
        reasoning=str(record.get("reasoning", ""))[:4000],
        supporting_passages=record.get("supporting_passages", []),
        contradicting_passages=record.get("contradicting_passages", []),
        qualifications=record.get("qualifications", []),
        origin_label=str(record.get("origin_label", ""))[:40],
        confidence=record.get("confidence"),
        method=str(record.get("method", ""))[:60]))


def verify_item(db, check, item, version, only: set[str] | None = None) -> dict:
    """Run (selected) dimensions for one item. Failures are contained per
    dimension; every executed dimension persists exactly one row."""
    from app.citation import resolve as R2
    parsed = dict(item.parsed or {})
    kind = item.authority_kind or "judgment"
    selected_only = only or set()
    outcomes: dict[str, str] = {}

    def run(dim):
        return not selected_only or dim in selected_only

    # resolution always runs when any resolution-dependent dimension runs
    resolution = None
    if run("EXISTENCE") or run("IDENTITY") or run("SOURCE") or run("QUOTATION") \
            or run("PROPOSITION") or run("TRACEABILITY"):
        try:
            resolution = R2.resolve(db, parsed, kind)
        except Exception as e:
            resolution = {"status": "error", "candidates": [], "selected": None,
                          "error": f"{type(e).__name__}: {e}"}
    snapshot = dict(check.snapshots.get(item.id, {}) or {})
    if resolution and resolution.get("selected"):
        # record the current resolution on the item; history lives in snapshots
        item.authority_id = resolution["selected"]["card"]["id"]
        item.authority_kind = resolution.get("kind", item.authority_kind or "judgment")
    if resolution and resolution.get("selected") and (
            run("SOURCE") or run("QUOTATION") or run("PROPOSITION") or run("TRACEABILITY")):
        try:
            snapshot = R2.freeze_authority(
                db, resolution.get("kind", kind),
                resolution["selected"]["card"]["id"])
        except Exception as e:
            snapshot = {"freeze_error": f"{type(e).__name__}: {e}"}
    snaps = dict(check.snapshots or {})
    snaps[item.id] = snapshot
    check.snapshots = snaps

    results = []

    def emit(dimension, payload):
        row = _row(db, check.id, item.id, version, dimension,
                   payload["outcome"], payload.get("explanation", ""),
                   payload.get("evidence", {}), payload.get("confidence"),
                   payload.get("method", ""), payload.get("provider", ""))
        results.append(row)
        outcomes[dimension] = payload["outcome"]

    if run("EXISTENCE"):
        try:
            if resolution.get("status") == "error":
                raise RuntimeError(resolution.get("error", "resolution failed"))
            emit("EXISTENCE", dim_existence(db, check.id, item.id, version, resolution))
        except Exception as e:
            emit("EXISTENCE", {"outcome": "SOURCE_UNAVAILABLE", "method": "corpus-search",
                               "explanation": f"Authority lookup failed: {type(e).__name__}.",
                               "evidence": {"error": str(e)[:500]}})
    if run("IDENTITY"):
        try:
            payload, mism = dim_identity(db, check.id, item.id, version, parsed,
                                         resolution or {}, kind)
            emit("IDENTITY", payload)
            _persist_mismatches(db, check.id, item.id, version, mism)
        except Exception as e:
            emit("IDENTITY", {"outcome": "UNABLE_TO_VERIFY", "method": "field-compare",
                              "explanation": f"Identity comparison failed: {type(e).__name__}.",
                              "evidence": {}})
    if run("SOURCE"):
        try:
            emit("SOURCE", dim_source(snapshot))
        except Exception as e:
            emit("SOURCE", {"outcome": "UNABLE_TO_VERIFY", "method": "provenance",
                            "explanation": f"Source assessment failed: {type(e).__name__}.",
                            "evidence": {}})
    if run("QUOTATION"):
        try:
            quote = item.submitted_quote or check.supplied_quotation or ""
            emit("QUOTATION", dim_quotation(quote, snapshot, parsed))
        except Exception as e:
            emit("QUOTATION", {"outcome": "UNABLE_TO_VERIFY", "method": "quote-compare",
                               "explanation": f"Quotation comparison failed: {type(e).__name__}.",
                               "evidence": {}})
    if run("PROPOSITION"):
        try:
            payload, record = dim_proposition(check.supplied_proposition or "", snapshot)
            emit("PROPOSITION", payload)
            _persist_assessment(db, check.id, item.id, version, record)
        except Exception as e:
            emit("PROPOSITION", {"outcome": "UNABLE_TO_VERIFY",
                                 "method": "proposition-assess",
                                 "explanation": f"Proposition assessment failed: {type(e).__name__}.",
                                 "evidence": {}})
    if run("TRACEABILITY"):
        try:
            emit("TRACEABILITY", dim_traceability(parsed, resolution or {}, snapshot))
        except Exception as e:
            emit("TRACEABILITY", {"outcome": "UNABLE_TO_VERIFY", "method": "trace-check",
                                  "explanation": f"Traceability check failed: {type(e).__name__}.",
                                  "evidence": {}})
    return outcomes


def finalize(db, check, version, all_outcomes: list[dict], trigger: str, user_id: str):
    """Aggregate item outcomes into check overall, freeze a version snapshot."""
    from app.db.models import CitationCheckVersion
    fixture_backed = False
    for item, outcomes in all_outcomes:
        snaps = check.snapshots.get(item.id, {}) if check.snapshots else {}
        item_fixture = bool((snaps.get("authority") or {}).get("is_fixture"))
        fixture_backed = fixture_backed or item_fixture
        item.overall_status = aggregate(outcomes, item_fixture) if outcomes else "PENDING_REVIEW"
    check.fixture_backed = fixture_backed
    # check overall = worst across items by severity order
    severity = ["FAILED_VERIFICATION", "SOURCE_UNAVAILABLE", "INSUFFICIENT_SOURCE",
                "AMBIGUOUS", "PENDING_REVIEW", "PARTIALLY_VERIFIED",
                "VERIFIED_WITH_LIMITATIONS", "VERIFIED"]
    item_statuses = [i.overall_status for i, _ in all_outcomes]
    overall = "PENDING_REVIEW"
    for level in severity:
        if level in item_statuses:
            overall = level
            break
    if fixture_backed and overall == "VERIFIED":
        overall = "VERIFIED_WITH_LIMITATIONS"
    check.overall_status = overall
    check.version_number = version
    snap_rows = []
    for item, outcomes in all_outcomes:
        snap_rows.append({"item_id": item.id, "outcomes": outcomes,
                          "overall": item.overall_status})
    db.add(CitationCheckVersion(check_id=check.id, version_number=version,
                               overall_status=overall,
                               results_snapshot={"items": snap_rows,
                                                 "fixture_backed": fixture_backed},
                               trigger=trigger, created_by=user_id))
    db.commit()
    return overall


def create_check(db, *, org_id, user_id, source_kind="manual",
                 submitted_text="", parsed=None, proposition="",
                 quotation="", authority_kind="judgment",
                 case_id=None, report_id=None, document_id=None,
                 items: list[dict] | None = None) -> object:
    from app.db.models import CitationCheck, CitationCheckItem
    check = CitationCheck(
        organization_id=org_id, case_id=case_id, user_id=user_id,
        source_kind=source_kind, submitted_text=submitted_text[:8000],
        parsed=parsed or {}, supplied_proposition=(proposition or "")[:4000],
        supplied_quotation=(quotation or "")[:4000],
        authority_kind=authority_kind, report_id=report_id,
        document_id=document_id)
    db.add(check)
    db.flush()
    rows = []
    if items:
        for n, it in enumerate(items):
            rows.append(CitationCheckItem(
                check_id=check.id, item_index=n,
                char_start=it.get("char_start"), char_end=it.get("char_end"),
                page_number=it.get("page_number"),
                submitted_quote=(it.get("submitted_quote") or "")[:4000],
                parsed=it.get("parsed") or {},
                authority_kind=it.get("kind") or authority_kind))
    else:
        rows.append(CitationCheckItem(
            check_id=check.id, item_index=0,
            submitted_quote=(quotation or "")[:4000],
            parsed=parsed or {}, authority_kind=authority_kind))
    for r in rows:
        db.add(r)
    db.flush()
    return check


def _carry_forward(db, check, item, version: int, only: set[str],
                   outcomes: dict) -> dict:
    """Copy prior-version rows for untouched dimensions into the new version."""
    from app.db.models import (CitationDimensionResult, CitationMismatch,
                               CitationPropositionAssessment)
    merged = dict(outcomes)
    for prev in db.query(CitationDimensionResult).filter_by(
            check_id=check.id, item_id=item.id,
            version_number=version - 1).all():
        if prev.dimension in only or prev.dimension in merged:
            continue
        db.add(CitationDimensionResult(
            check_id=check.id, item_id=item.id, version_number=version,
            dimension=prev.dimension, outcome=prev.outcome,
            explanation=prev.explanation, evidence=prev.evidence,
            confidence=prev.confidence,
            method=(prev.method + "+carried-forward")[:60],
            provider=prev.provider, verified_at=_now()))
        merged[prev.dimension] = prev.outcome
    for prev in db.query(CitationPropositionAssessment).filter_by(
            check_id=check.id, item_id=item.id,
            version_number=version - 1).all():
        if "PROPOSITION" in only:
            continue
        db.add(CitationPropositionAssessment(
            check_id=check.id, item_id=item.id, version_number=version,
            assessment=prev.assessment, reasoning=prev.reasoning,
            supporting_passages=prev.supporting_passages,
            contradicting_passages=prev.contradicting_passages,
            qualifications=prev.qualifications,
            origin_label=prev.origin_label, confidence=prev.confidence,
            method=(prev.method + "+carried-forward")[:60]))
    for prev in db.query(CitationMismatch).filter_by(
            check_id=check.id, item_id=item.id,
            version_number=version - 1).all():
        if "IDENTITY" in only:
            continue
        db.add(CitationMismatch(
            check_id=check.id, item_id=item.id, version_number=version,
            dimension=prev.dimension, field=prev.field,
            supplied=prev.supplied, retrieved=prev.retrieved, kind=prev.kind))
    return merged


def run_all(db, check, user_id: str, only: set[str] | None = None,
            trigger: str = "create") -> dict:
    from app.db.models import CitationCheckItem
    version = (check.version_number or 1) if trigger == "create" else (check.version_number or 1) + 1
    items = db.query(CitationCheckItem).filter_by(check_id=check.id).order_by(
        CitationCheckItem.item_index.asc()).all()
    all_outcomes = []
    for item in items:
        outcomes = verify_item(db, check, item, version, only)
        if only:
            # partial rerun: carry untouched dimensions forward so every
            # version stays a complete, comparable snapshot. Carried rows are
            # labelled, never presented as fresh runs.
            outcomes = _carry_forward(db, check, item, version, only, outcomes)
        all_outcomes.append((item, outcomes))
    overall = finalize(db, check, version, all_outcomes, trigger, user_id)
    db.refresh(check)
    return {"check_id": check.id, "overall_status": overall,
            "version": version, "items": len(items)}
