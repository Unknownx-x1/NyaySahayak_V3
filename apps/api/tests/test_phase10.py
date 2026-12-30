"""Phase 10 unified workspace + case preparation reports.

HTTP style like the Phase 7-9 suites (runs in CI with sockets). Local
sandbox verification of the same behaviors lives in scratch-phase10/.
"""
import pytest
from tests.conftest import TestSession, make_org_case, register

PLAINT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Suit No. 123 of 2024
Plaintiff: Ramesh Kumar S/o Suresh Kumar
Defendant: M/s Sharma Traders Pvt Ltd
The plaintiff alleges that the defendant failed to deliver the consignment of goods on 12th March 2024 despite receiving an advance payment of Rs. 5,00,000.
The plaintiff relies on the email dated 01/02/2024 marked as Exhibit P-1.
The agreement was executed in 2021.
PRAYER
(a) Pass a decree for Rs. 5,00,000 with interest at 12 percent per annum; the plaintiff relies on Exhibit P-1.
(b) Award costs of the suit to the plaintiff.
"""

WRITTEN_STATEMENT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Written Statement on behalf of the Defendant
The defendant admits that Rs. 50,000 was received from the plaintiff on 5th January 2023.
The defendant relies on Annexure D-1, being the agreement dated 10th February 2023.
The defendant states that the defendant delivered the consignment of goods on 14th March 2024.
"""

UNICODE_NOTE = """Office note —Unicode probe—: the witness wrote धोखाधड़ी on the margin.
Amount confirmed: Rs. 5,00,000. Signed 02/03/2024.
"""


def _setup(client, email="a@example.com", extra_docs=()):
    from app.evidence.mapping import build_evidence_map
    from app.evidence.timeline import build_timeline
    from app.graph.build import build_graph
    from app.intel.orchestrate import run_extraction
    from app.tasks import process_document
    user, h = register(client, email=email)
    org, case = make_org_case(client, h)
    db = TestSession()
    try:
        for fname, text in (("plaint.txt", PLAINT), ("ws.txt", WRITTEN_STATEMENT), *extra_docs):
            r = client.post(f"/api/v1/cases/{case['id']}/documents",
                            files={"file": (fname, text.encode(), "text/plain")}, headers=h)
            assert r.status_code == 201, r.text
            doc = r.json()["document"]
            assert process_document(doc["id"], db=db)["status"] == "COMPLETED"
            run_extraction(doc["id"], db=db)
        build_graph(case["id"], db=db)
        build_evidence_map(case["id"], db=db)
        build_timeline(case["id"], db=db)
    finally:
        db.close()
    return user, h, org, case


def _seed_research(client, h, org, case):
    r = client.post("/api/v1/research/ingest-fixtures",
                    json={"organization_id": org["id"]}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/research/query",
                    json={"question": "What must be proved for cheating under section 420 of the Indian Penal Code?",
                          "organization_id": org["id"], "case_id": case["id"]}, headers=h)
    assert r.status_code == 201, r.text
    rep = r.json()["report"]
    judgments = client.get("/api/v1/research/judgments",
                           params={"organization_id": org["id"], "q": "cheating"}).json()["judgments"]
    assert judgments, "fixture corpus must yield a judgment"
    jid = judgments[0]["id"]
    r = client.post(f"/api/v1/cases/{case['id']}/research/saved",
                    json={"authority_kind": "judgment", "authority_id": jid,
                          "note": "lead authority"}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/citations/checks",
                    json={"citation": {"case_title": "Sharma v State",
                                       "citation": "2021 INSC 000 (fixture)"},
                          "organization_id": org["id"], "case_id": case["id"],
                          "quotation": ("Fixture paragraph 12: we hold that dishonest inducement "
                                        "to deliver property is the essence of the offence. [FIXTURE]"),
                          "proposition": "Dishonest inducement to deliver property is essential."},
                    headers=h)
    assert r.status_code == 201, r.text
    return rep


def _start_arena(client, h, case):
    import app.arena.orchestrate as O
    monkey = pytest.MonkeyPatch()
    monkey.setattr(O, "broker_up", lambda: False)
    try:
        r = client.post("/api/v1/arena/simulations",
                        json={"case_id": case["id"], "sim_type": "hearing_prep",
                              "title": "Prep",
                              "config": {"position": "The plaintiff is entitled to a decree.",
                                         "issues": ["Delivery on 14 March 2024?"]}}, headers=h)
        assert r.status_code == 201, r.text
        sim = r.json()["simulation"]
        r = client.post(f"/api/v1/arena/simulations/{sim['id']}/start", json={}, headers=h)
        assert r.status_code in (200, 202), r.text
        return sim
    finally:
        monkey.undo()


def _inline(client, h, case_id, report_id, config=None):
    import app.reports.pipeline as P
    monkey = pytest.MonkeyPatch()
    monkey.setattr(P, "queue_or_run", lambda rid, uid, db=None: P.generate_version(
        TestSession(), rid, uid))
    try:
        body = {"config": config} if config is not None else {}
        r = client.post(f"/api/v1/cases/{case_id}/reports/{report_id}/generate",
                        json=body, headers=h)
    finally:
        monkey.undo()
    assert r.status_code == 202, r.text
    return r.json()


# ---- 1 overview / 2 selection / 5 permissions / 23-24 isolation ----

def test_overview_counts_checklist_and_activity(client):
    _, h, _org, case = _setup(client)
    r = client.get(f"/api/v1/cases/{case['id']}/workspace/overview", headers=h)
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["counts"]["documents"] == 2
    assert ov["counts"]["facts"] > 0 and ov["counts"]["claims"] >= 2
    assert ov["counts"]["timeline_events"] > 0
    keys = {s["key"] for s in ov["preparation"]}
    assert {"documents", "intelligence", "evidence", "timeline", "report"} <= keys
    assert all("href" in s and s["href"].startswith("/") for s in ov["preparation"])
    assert not any("%" in str(s) for s in ov["preparation"])
    assert ov["activity"], "uploads/processing must leave activity rows"


def test_report_config_validation(client):
    _, h, _org, case = _setup(client)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "nope", "title": "x"}, headers=h)
    assert r.status_code == 422
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation", "title": "T"}, headers=h)
    assert r.status_code == 201, r.text
    rid = r.json()["report"]["id"]
    bad = {"sections": ["claims", "nope"], "source_detail": "standard",
           "include_unreviewed": False}
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                    json={"config": bad}, headers=h)
    assert r.status_code == 422
    bad2 = {"sections": ["claims"], "source_detail": "verbose",
            "include_unreviewed": False}
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                    json={"config": bad2}, headers=h)
    assert r.status_code == 422
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                    json={"config": {"sections": []}}, headers=h)
    assert r.status_code == 422


def test_cross_case_selection_rejected(client):
    from app.db.models import Document
    _, h, _org, case = _setup(client)
    with type(client)(client.app) as other_client:
        _, _, _, case_b = _setup(other_client, email="b@example.com")
    db = TestSession()
    try:
        foreign = db.query(Document).filter_by(case_id=case_b["id"]).first()
        assert foreign is not None
        foreign_id = foreign.id
    finally:
        db.close()
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "evidence_only", "title": "X"}, headers=h)
    assert r.status_code == 201, r.text
    rid = r.json()["report"]["id"]
    for bad_ids in (["00000000-0000-0000-0000-000000000000"], [foreign_id]):
        cfg = {"sections": ["claims"], "document_ids": bad_ids,
               "source_detail": "standard", "include_unreviewed": False}
        r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                        json={"config": cfg}, headers=h)
        assert r.status_code == 422 and "document_ids" in r.text, r.text


def test_viewer_read_only_and_isolation(client):
    from app.db.models import OrganizationMember, User
    _, h, org, case = _setup(client)
    _, h2 = register(client, email="v@example.com")
    db = TestSession()
    try:
        u2 = db.query(User).filter_by(email="v@example.com").one()
        db.add(OrganizationMember(organization_id=org["id"], user_id=u2.id, role="viewer"))
        db.commit()
    finally:
        db.close()
    assert client.get(f"/api/v1/cases/{case['id']}/workspace/overview", headers=h2).status_code == 200
    assert client.get(f"/api/v1/cases/{case['id']}/reports", headers=h2).status_code == 200
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation"}, headers=h2)
    assert r.status_code == 403
    _, h3 = register(client, email="other@example.com")
    org3, _ = make_org_case(client, h3)
    assert org3["id"] != org["id"]
    r = client.get(f"/api/v1/cases/{case['id']}/workspace/overview", headers=h3)
    assert r.status_code in (403, 404)


# ---- 3 preview / 6-7 generation / 26 idempotency ----

def test_preview_outline_and_full_generation(client):
    from app.db.models import AuditLog
    _, h, org, case = _setup(client)
    _seed_research(client, h, org, case)
    _start_arena(client, h, case)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation", "title": "Hearing prep"}, headers=h)
    rid = r.json()["report"]["id"]
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/preview",
                    json={"config": {"sections": ["case_overview", "claims", "statutes", "arena_findings"],
                                     "source_detail": "standard", "include_unreviewed": False}}, headers=h)
    assert r.status_code == 200, r.text
    outline = r.json()["outline"]
    assert [s["key"] for s in outline["sections"]] == ["case_overview", "claims", "statutes", "arena_findings"]
    assert outline["fingerprint"]
    res = _inline(client, h, case["id"], rid, {
        "sections": ["case_overview", "claims", "statutes", "arena_findings"],
        "source_detail": "standard", "include_unreviewed": False})
    assert res["state"] == "completed"
    db = TestSession()
    try:
        acts = {a.action for a in db.query(AuditLog).filter_by(case_id=case["id"]).all()}
    finally:
        db.close()
    assert "report.created" in acts and "report.generation_requested" in acts
    # Idempotent reuse: same config, unchanged sources → same version.
    res2 = _inline(client, h, case["id"], rid, {
        "sections": ["case_overview", "claims", "statutes", "arena_findings"],
        "source_detail": "standard", "include_unreviewed": False})
    assert res2["state"] == "reused" and res2["version_number"] == res["version_number"]


def test_pdf_docx_content_and_integrity(client):
    import fitz
    from docx import Document as DocxDocument
    _, h, org, case = _setup(client, extra_docs=(("unicode-note.txt", UNICODE_NOTE),))
    _seed_research(client, h, org, case)
    _start_arena(client, h, case)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation"}, headers=h)
    rid = r.json()["report"]["id"]
    res = _inline(client, h, case["id"], rid, {"include_unreviewed": True})
    assert res["state"] == "completed"
    v = res["version_number"]
    version = client.get(f"/api/v1/cases/{case['id']}/reports/{rid}/versions/{v}")
    assert version.status_code == 200, version.text
    assert version.json()["version"]["pdf_pages"] >= 4
    r = client.get(f"/api/v1/cases/{case['id']}/reports/{rid}/download",
                   params={"format": "pdf", "version": v}, headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert "application/pdf" in r.headers["content-type"]
    text = "".join(p.get_text() for p in fitz.open(stream=r.content, filetype="pdf"))
    for needle in ["Sharma v State", "Case preparation report", "Contents", "Limitations and disclaimers",
                   "Computed summary", "Fixture", "not a judicial outcome", "Rs.", "Page 1 of",
                   "धोखाधड़ी", "—"]:
        assert needle in text, needle
    assert "70%" not in text and "win probability" not in text
    r = client.get(f"/api/v1/cases/{case['id']}/reports/{rid}/download",
                   params={"format": "docx", "version": v}, headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    import io as _io
    doc = DocxDocument(_io.BytesIO(r.content))
    paras = [p.text for p in doc.paragraphs]
    assert any(p.startswith("1. Case overview") for p in paras)
    assert any("Limitations and disclaimers" in p for p in paras)
    assert len(doc.tables) >= 2
    assert any("Table Grid" in (t.style.name if t.style else "") for t in doc.tables)
    # TOC field present (Word fills it on open).
    assert any("TOC" in p._p.xml for p in doc.paragraphs)
    # Integrity: sha recorded at generation matches served bytes.
    db = TestSession()
    try:
        from app.db.models import ReportVersion
        row = db.query(ReportVersion).filter_by(report_id=rid, version_number=v).one()
        import hashlib
        assert row.pdf_sha256 == hashlib.sha256(
            client.get(f"/api/v1/cases/{case['id']}/reports/{rid}/download",
                       params={"format": "pdf", "version": v}, headers=h).content).hexdigest()
        assert row.pdf_pages >= 4 and row.source_fingerprint
    finally:
        db.close()


# ---- 13 stale/history / 16 failure / 22 download auth / 27 task ----

def test_stale_detection_and_history_immutable(client):
    from app.db.models import ReportVersion
    _, h, _org, case = _setup(client)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation", "title": "T"}, headers=h)
    rid = r.json()["report"]["id"]
    res = _inline(client, h, case["id"], rid, {})
    assert res["state"] == "completed"
    db = TestSession()
    try:
        v1 = db.query(ReportVersion).filter_by(report_id=rid, version_number=1).one()
        fp1, cfg1 = v1.source_fingerprint, dict(v1.config)
    finally:
        db.close()
    # New case activity → thread goes stale.
    r = client.post(f"/api/v1/cases/{case['id']}/documents",
                    files={"file": ("later.txt", b"Later note signed 04/04/2024.", "text/plain")}, headers=h)
    assert r.status_code == 201
    r = client.get(f"/api/v1/cases/{case['id']}/reports", headers=h)
    assert r.json()["reports"][0]["stale"] is True
    res2 = _inline(client, h, case["id"], rid)
    assert res2["state"] == "completed" and res2["version_number"] == 2
    db = TestSession()
    try:
        v1b = db.query(ReportVersion).filter_by(report_id=rid, version_number=1).one()
        assert v1b.source_fingerprint == fp1 and dict(v1b.config) == cfg1
        assert db.query(ReportVersion).filter_by(report_id=rid, version_number=2).one().source_fingerprint != fp1
    finally:
        db.close()


def test_failed_generation_preserves_previous_version(client, monkeypatch):
    import app.reports.render_pdf as RP
    _, h, _org, case = _setup(client)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "evidence_only", "title": "E"}, headers=h)
    rid = r.json()["report"]["id"]
    res = _inline(client, h, case["id"], rid, {})
    assert res["state"] == "completed"
    monkeypatch.setattr(RP, "render_pdf", lambda blocks, meta: (_ for _ in ()).throw(RuntimeError("boom")))
    res2 = _inline(client, h, case["id"], rid,
                   {"sections": ["case_overview", "extracted_facts"],
                    "source_detail": "standard", "include_unreviewed": True})
    assert res2["state"] == "failed" and "boom" in res2["error"]
    r = client.get(f"/api/v1/cases/{case['id']}/reports/{rid}", headers=h)
    assert r.json()["report"]["latest_version_number"] == 1
    assert r.json()["report"]["status"] == "FAILED"
    r = client.get(f"/api/v1/cases/{case['id']}/reports/{rid}/download",
                   params={"format": "pdf", "version": 1}, headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_download_auth_tenant_and_case_isolation(client, monkeypatch):
    import app.reports.pipeline as P
    _, h, _org, case = _setup(client)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation", "title": "T"}, headers=h)
    rid = r.json()["report"]["id"]
    monkey = pytest.MonkeyPatch()
    monkey.setattr(P, "queue_or_run", lambda rid_, uid, db=None: P.generate_version(
        TestSession(), rid_, uid))
    try:
        r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                        json={}, headers=h)
        assert r.status_code == 422  # no config anywhere yet
        r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                        json={"config": {"sections": ["case_overview"],
                                         "source_detail": "standard",
                                         "include_unreviewed": False}}, headers=h)
        assert r.status_code == 202, r.text
    finally:
        monkey.undo()
    with type(client)(client.app) as stranger:
        url = f"/api/v1/cases/{case['id']}/reports/{rid}/download"
        assert stranger.get(url, params={"format": "pdf"}).status_code == 401
        _, h3 = register(stranger, email="stranger@example.com")
        make_org_case(stranger, h3)
        assert stranger.get(url, params={"format": "pdf"}).status_code in (403, 404)
    _, other_case = make_org_case(client, h)
    r = client.get(f"/api/v1/cases/{other_case['id']}/reports/{rid}/versions/1", headers=h)
    assert r.status_code == 404


def test_cancel_queued_generation(client, monkeypatch):
    import app.reports.pipeline as P
    _, h, _org, case = _setup(client)
    r = client.post(f"/api/v1/cases/{case['id']}/reports",
                    json={"report_type": "full_preparation", "title": "C"}, headers=h)
    rid = r.json()["report"]["id"]
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/cancel", json={}, headers=h)
    assert r.status_code == 422  # nothing running yet
    monkeypatch.setattr(P, "queue_or_run",
                        lambda rid_, uid, db=None: {"queued": True, "task_id": "t-noop"})
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/generate",
                    json={"config": {"sections": ["case_overview"],
                                     "source_detail": "standard",
                                     "include_unreviewed": False}}, headers=h)
    assert r.status_code == 202 and r.json()["state"] == "queued"
    r = client.post(f"/api/v1/cases/{case['id']}/reports/{rid}/cancel", json={}, headers=h)
    assert r.status_code == 200 and r.json()["report"]["status"] == "CANCELLED"


def test_generation_task_contract():
    from app.reports.pipeline import generate_version
    db = TestSession()
    try:
        with pytest.raises(ValueError):
            generate_version(db, "00000000-0000-0000-0000-000000000000", "u")
        from app.worker import generate_case_report_task
        with pytest.raises(Exception):
            generate_case_report_task.run("00000000-0000-0000-0000-000000000000", "u")
    finally:
        db.close()


# ---- 6-12 provenance unit checks (no HTTP needed) ----

def _snapshot(client, h, case, **cfg_kw):
    from app.reports.assemble import build_snapshot
    from app.reports.types import normalize_config
    base = {"sections": ["case_background", "claims", "claim_evidence_mapping", "statutes",
                         "judgments", "research_findings", "citation_verification",
                         "arena_findings", "timeline", "graph_summary", "limitations"],
            "source_detail": "standard", "include_unreviewed": False}
    base.update(cfg_kw)
    db = TestSession()
    try:
        return build_snapshot(db, case["id"], normalize_config(base, "full_preparation"))
    finally:
        db.close()


def test_snapshot_preserves_provenance_and_epistemics(client):
    _, h, org, case = _setup(client)
    _seed_research(client, h, org, case)
    snap = _snapshot(client, h, case, include_unreviewed=True)
    allege = [f for f in snap["facts"] if f["epistemic"] == "ALLEGATION"]
    assert allege, "charge-like facts must keep the ALLEGATION label"
    assert all(f["document"] and f["review"] for f in snap["facts"])
    assert all(c["review"] and "provenance" in c for c in snap["claims"])
    assert all("review" in ln and "origin" in ln for ln in snap["evidence_map"]["links"])
    assert snap["timeline"]["entries"] and all(
        e["date_as_written"] and e["precision"] for e in snap["timeline"]["entries"])
    assert snap["fingerprint"] and len(snap["fingerprint"]) == 64


def test_snapshot_fixture_and_citation_status(client):
    from app.reports.content import build_blocks
    _, h, org, case = _setup(client)
    _seed_research(client, h, org, case)
    snap = _snapshot(client, h, case)
    assert snap["citations"], "seeded citation check must appear"
    assert all(c["overall"] for c in snap["citations"])
    assert snap["saved_authorities"], "saved authority must appear"
    assert any(a.get("is_fixture") for a in snap["saved_authorities"])
    blocks = build_blocks(snap, {"sections": ["judgments", "citation_verification"],
                                 "source_detail": "standard", "include_unreviewed": False}, {})
    texts = [str(bl.get("text", "")) for bl in blocks if bl.get("kind") == "p"]
    rows = [str(r) for bl in blocks if bl.get("kind") == "record" for r in bl.get("rows", [])]
    assert any("FIXTURE" in t for t in texts + rows)


def test_arena_disclaimer_and_hypothetical_split(client):
    from app.reports.content import build_blocks
    _, h, _org, case = _setup(client)
    _start_arena(client, h, case)
    snap = _snapshot(client, h, case)
    assert snap["simulations"], "arena simulation must appear in snapshot"
    blocks = build_blocks(snap, {"sections": ["arena_findings"],
                                 "source_detail": "standard", "include_unreviewed": False}, {})
    texts = " ".join(str(bl.get("text", "")) for bl in blocks)
    rows = " ".join(str(r) for bl in blocks if bl.get("kind") == "record" for r in bl.get("rows", []))
    assert "Simulation — not a judicial outcome" in texts
    assert "HYPOTHETICAL" in rows or "hypothetical" in rows.lower()


def test_unreviewed_toggle_and_timeline_range(client):
    from app.reports.assemble import build_snapshot, preview_outline
    from app.reports.types import normalize_config
    _, h, _org, case = _setup(client)
    db = TestSession()
    try:
        snap_off = build_snapshot(db, case["id"], normalize_config(
            {"sections": ["case_background", "claims"], "source_detail": "standard",
             "include_unreviewed": False}, "full_preparation"))
        snap_on = build_snapshot(db, case["id"], normalize_config(
            {"sections": ["case_background", "claims"], "source_detail": "standard",
             "include_unreviewed": True}, "full_preparation"))
    finally:
        db.close()
    assert len(snap_on["facts"]) >= len(snap_off["facts"])
    if len(snap_on["facts"]) != len(snap_off["facts"]):
        assert snap_off["excluded_unreviewed"] is True
    out = preview_outline({"sections": ["timeline"], "include_unreviewed": False}, snap_on)
    assert out["sections"][0]["key"] == "timeline"
    assert out["fingerprint"] == snap_on["fingerprint"]


def test_large_snapshot_is_bounded(client):
    from app.db.models import Document, ExtractionRun, ExtractedFact
    from app.reports.assemble import build_snapshot
    from app.reports.types import MAX_ITEMS_PER_SECTION, normalize_config
    _, h, _org, case = _setup(client)
    db = TestSession()
    try:
        doc = db.query(Document).filter_by(case_id=case["id"]).first()
        run = db.query(ExtractionRun).filter_by(case_id=case["id"]).order_by(
            ExtractionRun.created_at.desc()).first()
        for i in range(260):
            db.add(ExtractedFact(case_id=case["id"], organization_id=doc.organization_id,
                                 document_id=doc.id, extraction_run_id=run.id,
                                 statement_text=f"Bulk fact {i} about the advance payment.",
                                 page_number=1))
        db.commit()
        cfg = normalize_config({"sections": ["extracted_facts"],
                                "source_detail": "standard",
                                "include_unreviewed": True}, "full_preparation")
        snap = build_snapshot(db, case["id"], cfg)
    finally:
        db.close()
    assert len(snap["facts"]) == MAX_ITEMS_PER_SECTION
    assert any("truncated" in w for w in snap["warnings"])
