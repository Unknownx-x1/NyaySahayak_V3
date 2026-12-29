"""Idempotent ingestion: source sync, statutes, judgments, integrity checks."""
import hashlib


def sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", "replace")).hexdigest()


def _is_pg(db) -> bool:
    try:
        return db.bind.dialect.name == "postgresql"
    except Exception:
        return False


# ---------------------------------------------------------------- sources ---

def ensure_sources(db):
    from app.research.providers import ensure_default_sources
    return ensure_default_sources(db)


# ---------------------------------------------------------------- statutes ---

def ingest_statute(db, payload: dict, source_id: str | None = None,
                   is_fixture: bool = False, verification: str = "UNVERIFIED") -> dict:
    """Idempotent upsert keyed on (title, year). New texts append versions;
    existing version rows are never overwritten."""
    from sqlalchemy import func
    from app.db.models import Statute, StatutoryProvision, StatutoryVersion
    q = db.query(Statute).filter_by(title=payload["title"])
    if payload.get("year"):
        q = q.filter_by(year=payload["year"])
    st = q.first()
    checksum = sha(payload["title"] + str(payload.get("year")) + str(payload.get("act_number")))
    if st is None:
        st = Statute(source_id=source_id, title=payload["title"],
                      short_title=payload.get("short_title", ""),
                      act_number=payload.get("act_number", ""),
                      year=payload.get("year"),
                      enactment_date=payload.get("enactment_date"),
                      commencement_date=payload.get("commencement_date"),
                      issuing_authority=payload.get("issuing_authority", ""),
                      jurisdiction=payload.get("jurisdiction", "IN"),
                      official_source_url=payload.get("official_source_url", ""),
                      source_doc_ref=payload.get("source_doc_ref", payload.get("ref", "")),
                      status=payload.get("status", "in_force"),
                      checksum=checksum, is_fixture=is_fixture)
        db.add(st)
        db.flush()
    else:
        st.status = payload.get("status", st.status)
        st.checksum = checksum
    created_versions, created_provisions = 0, 0
    for v in payload.get("versions", []):
        v_checksum = sha(st.id + v.get("label", "") + str(v.get("effective_from")))
        existing = db.query(StatutoryVersion).filter_by(
            statute_id=st.id, checksum=v_checksum).first()
        if existing is None:
            existing = StatutoryVersion(
                statute_id=st.id, version_label=v.get("label", ""),
                text=v.get("text", ""), effective_from=v.get("effective_from"),
                effective_to=v.get("effective_to"),
                amendment_source=v.get("amendment_source", ""),
                commencement_notification=v.get("commencement_notification", ""),
                verification_status=verification, checksum=v_checksum,
                is_fixture=is_fixture)
            db.add(existing)
            db.flush()
            created_versions += 1
        for p in v.get("provisions", []):
            p_checksum = sha(st.id + existing.id + p.get("section", "") + p.get("text", ""))
            prow = db.query(StatutoryProvision).filter_by(
                statute_id=st.id, checksum=p_checksum).first()
            if prow is None:
                prow = StatutoryProvision(
                    statute_id=st.id, version_id=existing.id,
                    section_number=p.get("section", ""), heading=p.get("heading", ""),
                    provision_text=p.get("text", ""),
                    subsections=p.get("subsections", []),
                    commencement_date=p.get("commencement_date"),
                    effective_from=p.get("effective_from", v.get("effective_from")),
                    effective_to=p.get("effective_to", v.get("effective_to")),
                    amendment_history=p.get("amendment_history", []),
                    repeal_info=p.get("repeal_info", ""),
                    official_source_ref=p.get("official_source_ref", ""),
                    verification_status=verification, checksum=p_checksum,
                    is_fixture=is_fixture)
                if _is_pg(db):
                    prow.tsv = func.to_tsvector("english", (p.get("heading", "") or "") + " " + (p.get("text", "") or ""))
                db.add(prow)
                created_provisions += 1
    db.commit()
    return {"statute_id": st.id, "created_versions": created_versions,
            "created_provisions": created_provisions}


def ingest_relationships(db, statute_id_map: dict[str, str], payloads: list[dict]) -> int:
    """Ingest REPLACED_BY / CORRESPONDS_TO / ... links. Dedup on full key."""
    from app.db.models import StatutoryProvision, StatuteRelationship
    from app.research.providers import FIXTURE_STATUTES
    by_ref = {s["ref"]: s for s in FIXTURE_STATUTES}
    n = 0
    for p in payloads:
        from_id = statute_id_map.get(p.get("from_ref", ""))
        to_id = statute_id_map.get((by_ref.get(p.get("to_ref", ""), {}) or {}).get("ref", p.get("to_ref", "")))
        if not from_id or not to_id:
            continue
        rtype = p.get("type", "")
        from app.db.models import LEGAL_RELATIONSHIPS
        if rtype not in LEGAL_RELATIONSHIPS:
            continue
        from_prov = None
        if p.get("from_section"):
            from_prov = db.query(StatutoryProvision).filter_by(
                statute_id=from_id, section_number=p["from_section"]).first()
        exists = db.query(StatuteRelationship).filter_by(
            from_statute_id=from_id, to_statute_id=to_id,
            relationship_type=rtype).first()
        if exists:
            continue
        db.add(StatuteRelationship(
            from_statute_id=from_id,
            from_provision_id=from_prov.id if from_prov else None,
            to_statute_id=to_id, relationship_type=rtype,
            basis=p.get("basis", ""), source_ref=p.get("source_ref", ""),
            verification_status=p.get("verification_status", "CANDIDATE"),
            effective_date=p.get("effective_date")))
        n += 1
    db.commit()
    return n


def ingest_fixture_corpus(db) -> dict:
    """Seed the six criminal-law-transition statutes + three fixture judgments."""
    from app.db.models import LegalSource, Statute
    from app.research.providers import FIXTURE_JUDGMENTS, FIXTURE_STATUTES, ensure_default_sources
    ensure_default_sources(db)
    src = db.query(LegalSource).filter_by(source_key="fixture_dev").first()
    id_map: dict[str, str] = {}
    for s in FIXTURE_STATUTES:
        out = ingest_statute(db, {**s, "ref": s["ref"],
                                  "official_source_url": "", "source_doc_ref": "fixture:" + s["ref"]},
                             source_id=src.id if src else None,
                             is_fixture=True, verification="CANDIDATE")
        id_map[s["ref"]] = out["statute_id"]
    rel_payloads = []
    for s in FIXTURE_STATUTES:
        for r in s.get("relationships", []):
            rel_payloads.append({"from_ref": s["ref"], "to_ref": r["to_ref"],
                                 "type": r["type"], "basis": r["basis"],
                                 "source_ref": r["source_ref"],
                                 "effective_date": r.get("effective_date"),
                                 "verification_status": "CANDIDATE"})
    n_rel = ingest_relationships(db, id_map, rel_payloads)
    n_j = 0
    for j in FIXTURE_JUDGMENTS:
        n_j += ingest_judgment(db, j, source_id=src.id if src else None, is_fixture=True)["created"]
    existing = {s.title for s in db.query(Statute).all()}
    _ = existing
    return {"statutes": len(id_map), "relationships": n_rel, "judgments": n_j}


# --------------------------------------------------------------- judgments ---

def ingest_judgment(db, payload: dict, source_id: str | None = None,
                    is_fixture: bool = False, verification: str = "UNVERIFIED") -> dict:
    """Idempotent upsert keyed on checksum of (title, date, case_number)."""
    from sqlalchemy import func
    from app.db.models import (Judgment, JudgmentCitation, JudgmentParagraph,
                               LegalProposition, LegalTopic)
    checksum = sha(payload.get("case_title", "") + str(payload.get("judgment_date"))
                   + payload.get("case_number", ""))
    row = db.query(Judgment).filter_by(checksum=checksum).first()
    if row is None:
        row = Judgment(
            source_id=source_id, case_title=payload.get("case_title", ""),
            court=payload.get("court", ""), court_level=payload.get("court_level", "OTHER"),
            bench=payload.get("bench", ""), case_number=payload.get("case_number", ""),
            judgment_date=payload.get("judgment_date"),
            neutral_citation=payload.get("neutral_citation", ""),
            reported_citation=payload.get("reported_citation", ""),
            parties=payload.get("parties", []),
            statutes_cited=payload.get("statutes_cited", []),
            source_url=payload.get("source_url", ""),
            source_doc_ref=payload.get("source_doc_ref", payload.get("ref", "")),
            source_type="fixture" if is_fixture else "official",
            verification_status="CANDIDATE" if is_fixture else verification,
            verification_note="Fixture record — not a legal authority." if is_fixture else "",
            checksum=checksum, is_fixture=is_fixture,
            full_text="\n\n".join(p.get("para_text", "") for p in payload.get("paragraphs", [])))
        if _is_pg(db):
            row.tsv = func.to_tsvector("english", row.case_title + " " + row.full_text[:5000])
        db.add(row)
        db.flush()
        created = 1
    else:
        created = 0
    for p in payload.get("paragraphs", []):
        p_checksum = sha(row.id + str(p.get("para_number")) + p.get("para_text", ""))
        exists = db.query(JudgmentParagraph).filter_by(
            judgment_id=row.id, checksum=p_checksum).first()
        if exists is None:
            db.add(JudgmentParagraph(
                judgment_id=row.id, para_number=p.get("para_number"),
                para_text=p.get("para_text", ""),
                source_page=p.get("source_page"),
                source_url=p.get("source_url", ""),
                extraction_method=p.get("extraction_method", "fixture" if is_fixture else "manual"),
                extraction_confidence=p.get("extraction_confidence", 0.5),
                checksum=p_checksum))
    for c in payload.get("cites", []):
        from app.db.models import PRECEDENT_RELATIONSHIPS
        if c.get("relationship") not in PRECEDENT_RELATIONSHIPS:
            continue
        target = None
        if c.get("to_ref"):
            target = db.query(Judgment).filter(
                Judgment.source_doc_ref == "fixture:" + c["to_ref"]).first()
            if target is None:
                target = db.query(Judgment).filter(
                    Judgment.case_title.ilike(f"%{c['to_ref']}%")).first()
        exists = db.query(JudgmentCitation).filter_by(
            from_judgment_id=row.id,
            to_judgment_id=target.id if target else None,
            to_citation=c.get("to_citation", c.get("to_ref", "")),
            relationship=c["relationship"]).first()
        if exists is None:
            db.add(JudgmentCitation(
                from_judgment_id=row.id,
                to_judgment_id=target.id if target else None,
                to_citation=c.get("to_citation", c.get("to_ref", "")),
                relationship=c["relationship"],
                evidence_quote=c.get("evidence_quote", ""),
                verification_status="CANDIDATE"))
    for pr in payload.get("propositions", []):
        from app.db.models import PROPOSITION_ORIGINS
        if pr.get("origin") not in PROPOSITION_ORIGINS:
            continue
        topic = None
        if pr.get("topic"):
            topic = db.query(LegalTopic).filter_by(name=pr["topic"]).first()
            if topic is None:
                topic = LegalTopic(name=pr["topic"], description="")
                db.add(topic)
                db.flush()
        para = None
        if pr.get("para_number"):
            para = db.query(JudgmentParagraph).filter_by(
                judgment_id=row.id, para_number=pr["para_number"]).first()
        dup = db.query(LegalProposition).filter_by(
            judgment_id=row.id, statement=pr.get("statement", "")).first()
        if dup is None:
            db.add(LegalProposition(
                topic_id=topic.id if topic else None,
                statement=pr.get("statement", ""),
                judgment_id=row.id,
                paragraph_id=para.id if para else None,
                origin=pr.get("origin", "REQUIRES_VERIFICATION"),
                verification_status="CANDIDATE",
                quote_text=pr.get("quote_text", ""),
                is_fixture=is_fixture))
    db.commit()
    return {"judgment_id": row.id, "created": created}


# ------------------------------------------------------------ as-of-date ---

def _date_ok(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()[:10]
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    return None


def resolve_provision_as_of(db, statute_ref: str, section: str,
                            as_of: str) -> tuple[dict, dict]:
    """Return (provision_row_or_empty, resolution_note).

    Never invent applicability: when no version covers as_of, or dates are
    missing, return an uncertainty warning instead of a confident answer.
    """
    from app.db.models import Statute, StatutoryProvision
    st = db.query(Statute).filter(
        (Statute.short_title == statute_ref) | (Statute.title == statute_ref)
        | (Statute.source_doc_ref == "fixture:" + statute_ref)).first()
    if st is None:
        st = db.query(Statute).filter(Statute.title.ilike(f"%{statute_ref}%")).first()
    if st is None:
        return {}, {"status": "not_found",
                    "warning": f"No statute '{statute_ref}' in the available sources."}
    target = _date_ok(as_of)
    cands = db.query(StatutoryProvision).filter_by(
        statute_id=st.id, section_number=section).all()
    if not cands:
        return {}, {"status": "not_found",
                    "warning": f"Section {section} of {st.title} not found in available sources."}
    if target is None:
        dated = [c for c in cands if c.effective_from]
        chosen = dated[0] if dated else cands[0]
        return _provision_out(st, chosen), {
            "status": "uncertain_date",
            "warning": ("No usable as-of date was supplied; showing the earliest dated "
                        "provision record. Verify which version applied on the relevant event date."),
            "statute": st.title, "section": section}
    covering = [c for c in cands
                if (not c.effective_from or c.effective_from <= target)
                and (not c.effective_to or target <= c.effective_to)]
    if covering:
        covering.sort(key=lambda c: c.effective_from or "")
        chosen = covering[-1]
        uncertain = not chosen.effective_from or not chosen.effective_to
        note = {"status": "covered" if not uncertain else "covered_uncertain",
                "statute": st.title, "section": section, "as_of": target,
                "effective_from": chosen.effective_from, "effective_to": chosen.effective_to}
        if uncertain:
            note["warning"] = ("Temporal applicability is uncertain: the provision record "
                               "lacks a complete effective range. Verify commencement "
                               "against the official Gazette before relying on it.")
        return _provision_out(st, chosen), note
    cands_sorted = sorted(cands, key=lambda c: c.effective_from or "")
    return _provision_out(st, cands_sorted[-1]), {
        "status": "no_covering_version",
        "warning": (f"No ingested version of {st.title} s.{section} covers {target}. "
                    "Showing the latest available record; do not assume it applied on that date."),
        "statute": st.title, "section": section, "as_of": target}


def _provision_out(st, p) -> dict:
    return {"id": p.id, "statute_id": st.id, "statute_title": st.title,
            "statute_short": st.short_title, "section_number": p.section_number,
            "heading": p.heading, "provision_text": p.provision_text,
            "subsections": p.subsections or [],
            "commencement_date": p.commencement_date,
            "effective_from": p.effective_from, "effective_to": p.effective_to,
            "amendment_history": p.amendment_history or [],
            "repeal_info": p.repeal_info,
            "official_source_ref": p.official_source_ref,
            "verification_status": p.verification_status,
            "is_fixture": p.is_fixture}


def transition_context(db, as_of: str | None = None) -> dict:
    """Criminal-law transition map with commencement guardrails.

    Never equates old/new sections by number alone: relationships are only
    those ingested with an authoritative basis; anything else is flagged.
    """
    from app.db.models import StatuteRelationship
    pairs = [("IPC-1860", "BNS-2023"), ("CRPC-1973", "BNSS-2023"), ("IEA-1872", "BSA-2023")]
    out = []
    for old_ref, new_ref in pairs:
        rows = (db.query(StatuteRelationship)
                .join(__import__("app.db.models", fromlist=["Statute"]).Statute,
                      __import__("app.db.models", fromlist=["Statute"]).Statute.id
                      == StatuteRelationship.from_statute_id)
                .filter(__import__("app.db.models", fromlist=["Statute"]).Statute.source_doc_ref
                        == "fixture:" + old_ref).all())
        rels = [{"type": r.relationship_type, "basis": r.basis,
                 "effective_date": r.effective_date,
                 "verification_status": r.verification_status} for r in rows]
        out.append({"from": old_ref, "to": new_ref,
                    "commencement": "2024-07-01",
                    "relationships": rels,
                    "applicability_note": (
                        "Incidents before 2024-07-01 presumptively fall under the old code and "
                        "later ones under the new code, subject to savings provisions and the "
                        "commencement notification. Verify transitional provisions in the official "
                        "Gazette; this engine does not give a definitive applicability conclusion.")})
    return {"pairs": out, "as_of": as_of,
            "warning": ("Section numbers were NOT auto-mapped between old and new codes. "
                        "Use CORRESPONDS_TO links with an authoritative basis only.")}
