"""Phase 6 evidence mapping + case timeline: mapping, review, dates, conflicts, isolation."""
from tests.conftest import TestSession, make_org_case, register

PLAINT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Suit No. 123 of 2024
Plaintiff: Ramesh Kumar S/o Suresh Kumar
Defendant: M/s Sharma Traders Pvt Ltd
The plaintiff alleges that the defendant failed to deliver the consignment of goods on 12th March 2024 despite receiving an advance payment of Rs. 5,00,000.
The plaintiff relies on the email dated 01/02/2024 marked as Exhibit P-1.
The defendant issued a cheque for Rs. 2 lakh which was dishonoured in March 2022.
The agreement was executed in 2021.
The defendant will dispatch the goods a week later.
PRAYER
(a) Pass a decree for Rs. 5,00,000 with interest at 12 percent per annum; the plaintiff relies on Exhibit P-1.
(b) Award costs of the suit to the plaintiff.
"""

WRITTEN_STATEMENT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Written Statement on behalf of the Defendant
The defendant admits that Rs. 50,000 was received from the plaintiff on 5th January 2023.
The defendant denies the claim for Rs. 1,00,000 as damages for breach of the agreement.
The defendant relies on Annexure D-1, being the agreement dated 10th February 2023, and denies the damages claim for breach.
The defendant states that the defendant delivered the consignment of goods on 14th March 2024.
The defendant files this counter-claim seeking Rs. 1,00,000 as damages for breach of the agreement dated 10th February 2023.
"""

AFFIDAVIT = """ADDITIONAL AFFIDAVIT OF THE PLAINTIFF
The plaintiff further states that the defendant failed to deliver the consignment of goods on 15th March 2024 despite receiving an advance payment of Rs. 5,00,000.
"""

VOCAB_REL = {"SUPPORTS", "CHALLENGES", "CONTRADICTS_CANDIDATE",
             "CONTEXTUAL", "NEUTRAL", "UNDETERMINED"}
VOCAB_ORIGIN = {"EXPLICIT", "AI_SUGGESTED", "HUMAN"}


def _upload(client, h, case_id, filename, text):
    r = client.post(f"/api/v1/cases/{case_id}/documents",
                    files={"file": (filename, text.encode(), "text/plain")}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["document"]


def _process(doc_id):
    from app.tasks import process_document
    db = TestSession()
    try:
        return process_document(doc_id, db=db)
    finally:
        db.close()


def _extract(doc_id):
    from app.intel.orchestrate import run_extraction
    db = TestSession()
    try:
        return run_extraction(doc_id, db=db)
    finally:
        db.close()


def _setup(client, with_affidavit=True):
    _, h = register(client)
    _org, case = make_org_case(client, h)
    docs = []
    for fname, text in (("plaint.txt", PLAINT), ("ws.txt", WRITTEN_STATEMENT)):
        d = _upload(client, h, case["id"], fname, text)
        assert _process(d["id"])["status"] == "COMPLETED"
        _extract(d["id"])
        docs.append(d)
    if with_affidavit:
        d = _upload(client, h, case["id"], "affidavit.txt", AFFIDAVIT)
        assert _process(d["id"])["status"] == "COMPLETED"
        _extract(d["id"])
        docs.append(d)
    return h, case, docs


def _regen_evidence(client, h, case_id, expected=(202,)):
    r = client.post(f"/api/v1/cases/{case_id}/evidence/regenerate", json={"reason": "test"}, headers=h)
    assert r.status_code in expected, r.text
    return r.json()


def _regen_timeline(client, h, case_id, expected=(202,)):
    r = client.post(f"/api/v1/cases/{case_id}/timeline/regenerate", json={"reason": "test"}, headers=h)
    assert r.status_code in expected, r.text
    return r.json()


def _map(client, case_id):
    return client.get(f"/api/v1/cases/{case_id}/evidence/map?per_page=20").json()


# ---- evidence: reuse + explicit vs suggested ----

def test_evidence_reuses_intel_records(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    assert body["total"] >= 3  # two relief claims + counterclaim
    db = TestSession()
    try:
        from app.db.models import ExtractedClaim, EvidenceReference, FinancialRecord
        claim_ids = {c.id for c in db.query(ExtractedClaim).filter_by(case_id=case["id"]).all()}
        ev_ids = {e.id for e in db.query(EvidenceReference).filter_by(case_id=case["id"]).all()}
        ev_ids |= {f.id for f in db.query(FinancialRecord).filter_by(case_id=case["id"]).all()}
    finally:
        db.close()
    seen_claims, seen_ev = set(), set()
    for entry in body["claims"]:
        assert entry["claim"]["id"] in claim_ids
        seen_claims.add(entry["claim"]["id"])
        for links in entry["links"].values():
            for lnk in links:
                assert lnk["claim_id"] in claim_ids and lnk["evidence_ref_id"] in ev_ids
                assert lnk["relationship_type"] in VOCAB_REL and lnk["origin"] in VOCAB_ORIGIN
                seen_ev.add(lnk["evidence_ref_id"])
    assert seen_claims and seen_ev


def test_exhibit_citation_is_explicit_support(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    supports = [lnk for e in body["claims"] for lnk in e["links"].get("SUPPORTS", [])]
    explicit = [lnk for lnk in supports if lnk["origin"] == "EXPLICIT"]
    assert explicit, "claim citing Exhibit P-1 must link explicitly"
    for lnk in explicit:
        assert lnk["quote_text"] and lnk["document_id"] and lnk["page_number"]
        assert "P-1" in (lnk["provenance"].get("exhibit_ref", "") + lnk["quote_text"])
        assert lnk["review_status"] == "PENDING_REVIEW"


def test_denial_bridge_is_suggested_challenge(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    counter = next(e for e in body["claims"] if e["claim"]["claim_kind"] == "counterclaim")
    challenges = counter["links"].get("CHALLENGES", [])
    assert challenges, "denial bridge should propose a CHALLENGES candidate"
    assert all(c["origin"] == "AI_SUGGESTED" for c in challenges)
    assert all(c["review_status"] == "PENDING_REVIEW" for c in challenges)
    assert challenges[0]["provenance"].get("bridge_fact_id")


def test_amount_match_is_contextual_with_warning(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    contextual = [lnk for e in body["claims"] for lnk in e["links"].get("CONTEXTUAL", [])]
    fin = [lnk for lnk in contextual if lnk["evidence_kind"] == "financial"]
    assert fin, "financial record matching relief amount must map contextually"
    assert any("satisfy rather than support" in (lnk["provenance"].get("reason", "")) for lnk in fin)
    assert all(lnk["relationship_type"] not in ("SUPPORTS", "CHALLENGES") for lnk in fin)


def test_unrelated_claim_and_evidence_have_no_link(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    costs = next(e for e in body["claims"] if "costs" in (e["claim"]["description"] or "").lower())
    assert costs["coverage"] == "no_evidence" and costs["link_total"] == 0
    # every emitted SUPPORTS cites a real passage
    for entry in body["claims"]:
        for lnk in entry["links"].get("SUPPORTS", []):
            assert lnk["quote_text"], lnk


def test_coverage_states_without_predictions(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    ov = client.get(f"/api/v1/cases/{case['id']}/evidence/overview").json()
    assert set(ov["coverage"]) <= {"no_evidence", "awaiting_review", "partial", "supported",
                                   "challenged", "conflicting", "insufficient"}
    assert {"supported", "no_evidence", "awaiting_review"} <= set(ov["coverage"])
    assert "probability" not in str(ov).lower() and "success" not in str(ov).lower()


def test_claim_detail_contradictions_shape(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    cid = body["claims"][0]["claim"]["id"]
    det = client.get(f"/api/v1/cases/{case['id']}/evidence/claims/{cid}").json()
    assert det["claim"]["id"] == cid and isinstance(det["contradictions"], list)
    assert isinstance(det["coverage"], str)


# ---- evidence: review workflow ----

def _first_pending_challenge(client, case_id):
    body = _map(client, case_id)
    for entry in body["claims"]:
        for lnk in entry["links"].get("CHALLENGES", []):
            if lnk["review_status"] == "PENDING_REVIEW":
                return lnk
    raise AssertionError("no pending CHALLENGES link")


def test_review_accept_reject_correct_and_persist(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    ch = _first_pending_challenge(client, case["id"])
    r = client.patch(f"/api/v1/cases/{case['id']}/evidence/links/{ch['id']}",
                     json={"action": "accept", "note": "verified"}, headers=h)
    assert r.status_code == 200 and r.json()["link"]["review_status"] == "ACCEPTED"
    # reject another link
    body = _map(client, case["id"])
    other = next(lnk for e in body["claims"] for links in e["links"].values()
                 for lnk in links if lnk["review_status"] == "PENDING_REVIEW" and lnk["id"] != ch["id"])
    r = client.patch(f"/api/v1/cases/{case['id']}/evidence/links/{other['id']}",
                     json={"action": "reject"}, headers=h)
    assert r.json()["link"]["review_status"] == "REJECTED"
    # correct a relationship type
    r = client.patch(f"/api/v1/cases/{case['id']}/evidence/links/{other['id']}",
                     json={"action": "correct", "relationship_type": "NEUTRAL", "note": "context only"}, headers=h)
    assert r.json()["link"]["review_status"] == "CORRECTED"
    assert r.json()["link"]["relationship_type"] == "NEUTRAL"
    # force a new version with a fresh document
    d = _upload(client, h, case["id"], "extra.txt",
                "The plaintiff confirms dispatch details were shared on 2nd April 2024.")
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    v2 = _regen_evidence(client, h, case["id"])["version"]
    assert v2["version_number"] == 2
    links = client.get(f"/api/v1/cases/{case['id']}/evidence/links?per_page=200").json()["links"]
    by_key = {lnk["link_key"]: lnk for lnk in links}
    assert by_key[ch["link_key"]]["review_status"] == "ACCEPTED"
    assert by_key[other["link_key"]]["relationship_type"] == "NEUTRAL"
    # challenged coverage now visible on the counterclaim
    cov = _map(client, case["id"])
    counter = next(e for e in cov["claims"] if e["claim"]["claim_kind"] == "counterclaim")
    assert counter["coverage"] == "challenged"


def test_manual_link_lifecycle(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    body = _map(client, case["id"])
    costs = next(e for e in body["claims"] if e["coverage"] == "no_evidence")
    # pick any evidence item from another claim
    donor = next(lnk for e in body["claims"] for links in e["links"].values() for lnk in links)
    r = client.post(f"/api/v1/cases/{case['id']}/evidence/links",
                    json={"claim_id": costs["claim"]["id"],
                          "evidence_ref_id": donor["evidence_ref_id"],
                          "evidence_kind": donor["evidence_kind"],
                          "relationship_type": "SUPPORTS", "note": "counsel identified"}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["link"]["origin"] == "HUMAN"
    assert r.json()["link"]["review_status"] == "ACCEPTED"
    # duplicate rejected
    r = client.post(f"/api/v1/cases/{case['id']}/evidence/links",
                    json={"claim_id": costs["claim"]["id"],
                          "evidence_ref_id": donor["evidence_ref_id"],
                          "evidence_kind": donor["evidence_kind"],
                          "relationship_type": "SUPPORTS"}, headers=h)
    assert r.status_code == 409
    # unknown ids rejected
    r = client.post(f"/api/v1/cases/{case['id']}/evidence/links",
                    json={"claim_id": "nope", "evidence_ref_id": donor["evidence_ref_id"],
                          "evidence_kind": "evidence", "relationship_type": "SUPPORTS"}, headers=h)
    assert r.status_code == 422
    # withdraw removes from snapshot but keeps history (regeneration stays clean)
    manuals = None
    db = TestSession()
    try:
        from app.db.models import EvidenceManualLink
        manuals = db.query(EvidenceManualLink).filter_by(case_id=case["id"], status="ACTIVE").all()
    finally:
        db.close()
    assert manuals
    r = client.delete(f"/api/v1/cases/{case['id']}/evidence/links/manual/{manuals[0].id}", headers=h)
    assert r.status_code == 200
    d = _upload(client, h, case["id"], "extra2.txt", "The plaintiff confirms dispatch on 3rd April 2024.")
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    _regen_evidence(client, h, case["id"])
    links = client.get(f"/api/v1/cases/{case['id']}/evidence/links?per_page=200").json()["links"]
    assert not [lnk for lnk in links if lnk["claim_id"] == costs["claim"]["id"]
                and lnk["evidence_ref_id"] == donor["evidence_ref_id"] and lnk["origin"] == "HUMAN"]


def test_evidence_versions_idempotent_and_failure_safe(client):
    h, case, _docs = _setup(client)
    v1 = _regen_evidence(client, h, case["id"])["version"]
    again = _regen_evidence(client, h, case["id"])
    assert again.get("reused") is True and again["version"]["id"] == v1["id"]
    vers = client.get(f"/api/v1/cases/{case['id']}/evidence/versions").json()
    assert vers["total"] >= 1
    det = client.get(f"/api/v1/cases/{case['id']}/evidence/versions/{v1['id']}").json()
    assert det["version"]["id"] == v1["id"]
    # simulate a corrupted re-extraction: a new run arrives but the claim
    # rows were wiped -> generation must fail loudly and preserve v1
    d = _upload(client, h, case["id"], "extra.txt",
                "The plaintiff confirms dispatch details were shared on 2nd April 2024.")
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    db = TestSession()
    try:
        from app.db.models import ExtractedClaim
        for c in db.query(ExtractedClaim).filter_by(case_id=case["id"]).all():
            db.delete(c)
        db.commit()
    finally:
        db.close()
    _regen_evidence(client, h, case["id"], expected=(409,))
    vers = client.get(f"/api/v1/cases/{case['id']}/evidence/versions").json()["versions"]
    assert "FAILED" in {v["status"] for v in vers}
    # overview still serves the last valid snapshot (shown stale, with a
    # regenerate action) — the failure never replaces it
    ov = client.get(f"/api/v1/cases/{case['id']}/evidence/overview").json()
    assert ov["version"]["id"] == v1["id"] and ov["version"]["status"] == "STALE"
    assert ov["stale"] is True
    # the last valid snapshot is preserved in storage: never superseded or
    # deleted by the failed run (it was already STALE from the new extraction)
    db = TestSession()
    try:
        from app.db.models import EvidenceMapVersion
        stored = db.get(EvidenceMapVersion, v1["id"])
        assert stored is not None and stored.status in ("CURRENT", "STALE")
        live = db.query(EvidenceMapVersion).filter(
            EvidenceMapVersion.case_id == case["id"],
            EvidenceMapVersion.status.in_(("CURRENT", "STALE"))).all()
        assert [v.id for v in live] == [v1["id"]]
    finally:
        db.close()


def test_evidence_stale_after_new_extraction(client):
    h, case, _docs = _setup(client, with_affidavit=False)
    _regen_evidence(client, h, case["id"])
    assert client.get(f"/api/v1/cases/{case['id']}/evidence/overview").json()["stale"] is False
    d = _upload(client, h, case["id"], "affidavit.txt", AFFIDAVIT)
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    assert client.get(f"/api/v1/cases/{case['id']}/evidence/overview").json()["stale"] is True
    v2 = _regen_evidence(client, h, case["id"])["version"]
    assert v2["version_number"] == 2 and v2["status"] == "CURRENT"


def test_evidence_items_and_availability(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    items = client.get(f"/api/v1/cases/{case['id']}/evidence/items?per_page=50").json()
    assert items["total"] >= 2
    for it in items["items"]:
        assert it["availability"] in ("document_in_case_file", "reference_only")
        assert it["quote_text"] and it["document_id"]
    first = items["items"][0]
    det = client.get(f"/api/v1/cases/{case['id']}/evidence/items/{first['id']}").json()
    assert det["evidence"]["id"] == first["id"] and isinstance(det["links"], list)


# ---- timeline ----

def test_timeline_generation_exact_order(client):
    h, case, _docs = _setup(client)
    body = _regen_timeline(client, h, case["id"])
    assert body["version"]["status"] == "CURRENT" and body["version"]["event_count"] >= 6
    ev = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100").json()
    statuses = {e["date_status"] for e in ev["events"]}
    assert {"EXACT", "APPROXIMATE", "UNCERTAIN"} <= statuses
    norms = [e["normalized_date"] or "~~~~" for e in ev["events"]]
    assert norms == sorted(norms), norms
    first = ev["events"][0]
    assert first["normalized_date"] == "2021" and first["date_precision"] == "year"
    assert first["date_as_written"] == "2021"


def test_timeline_precision_and_document_date_separation(client):
    h, case, _docs = _setup(client)
    _regen_timeline(client, h, case["id"])
    ev = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100").json()["events"]
    by_norm = {e["normalized_date"]: e for e in ev if e["normalized_date"]}
    assert by_norm["2024-03-12"]["date_precision"] == "exact"
    assert by_norm["2022-03"]["date_precision"] == "month"
    assert by_norm["2022-03"]["date_status"] == "APPROXIMATE"
    assert by_norm["2021"]["date_status"] == "APPROXIMATE"
    rel = next(e for e in ev if e["date_precision"] == "relative")
    assert rel["date_status"] == "UNCERTAIN" and rel["normalized_date"] is None
    for e in ev:
        assert e["document_id"] and e["page_number"] and e["quote_text"] and e["extraction_run_id"]
        # occurrence date never equals the document timestamp
        assert e["document_date"] and not e["document_date"].startswith(e["normalized_date"] or "~~~~~")


def test_timeline_undated_events_accessible(client):
    h, case, _docs = _setup(client)
    _regen_timeline(client, h, case["id"])
    db = TestSession()
    try:
        from app.db.models import ExtractedEvent, ExtractionRun
        run_id = db.query(ExtractionRun).filter_by(case_id=case["id"]).order_by(
            ExtractionRun.created_at.desc()).first().id
        doc_id = _docs[0]["id"]
        db.add(ExtractedEvent(case_id=case["id"], organization_id=case["organization_id"],
                              document_id=doc_id, extraction_run_id=run_id,
                              event_category="meeting", description="An undated settlement discussion.",
                              date_as_written="", normalized_date=None, date_precision="unknown",
                              quote_text="An undated settlement discussion."))
        db.commit()
    finally:
        db.close()
    _regen_timeline(client, h, case["id"])
    ev = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100").json()["events"]
    undated = [e for e in ev if e["date_status"] == "UNDATED"]
    assert undated and ev[-1]["date_status"] == "UNDATED"
    hidden = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100&include_undated=false").json()
    assert all(e["date_status"] != "UNDATED" for e in hidden["events"])


def test_timeline_date_conflict_flagged(client):
    h, case, _docs = _setup(client)
    _regen_timeline(client, h, case["id"])
    confs = client.get(f"/api/v1/cases/{case['id']}/timeline/conflicts").json()
    assert confs["total"] == 1, confs
    cf = confs["conflicts"][0]
    assert cf["review_status"] == "PENDING_REVIEW"
    dates = {s["normalized_date"] for s in cf["statements"]}
    assert dates == {"2024-03-12", "2024-03-15"}
    assert all(s["quote"] and s["document_id"] and s["page_number"] for s in cf["statements"])
    assert "Neither" not in cf["reason"]  # reason must not pick a winner
    flagged = client.get(f"/api/v1/cases/{case['id']}/timeline/events?conflicts_only=true&per_page=50").json()
    assert flagged["total"] == 2
    r = client.patch(f"/api/v1/cases/{case['id']}/timeline/conflicts/{cf['id']}",
                     json={"action": "accept", "note": "counsel to verify"}, headers=h)
    assert r.json()["conflict"]["review_status"] == "ACCEPTED"


def test_timeline_event_review_and_date_correction_persist(client):
    h, case, _docs = _setup(client)
    _regen_timeline(client, h, case["id"])
    ev = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100").json()["events"]
    rel = next(e for e in ev if e["date_precision"] == "relative")
    r = client.patch(f"/api/v1/cases/{case['id']}/timeline/events/{rel['id']}",
                     json={"action": "needs_clarification", "note": "check week"}, headers=h)
    assert r.json()["entry"]["review_status"] == "NEEDS_CLARIFICATION"
    r = client.patch(f"/api/v1/cases/{case['id']}/timeline/events/{rel['id']}/date",
                     json={"date_as_written": "1st March 2024", "normalized_date": "2024-03-01",
                           "date_precision": "exact", "note": "witness confirmed"}, headers=h)
    assert r.json()["entry"]["review_status"] == "CORRECTED"
    assert r.json()["entry"]["date_status"] == "EXACT"
    r = client.patch(f"/api/v1/cases/{case['id']}/timeline/events/{rel['id']}/date",
                     json={"date_as_written": "x", "normalized_date": "March 2024",
                           "date_precision": "exact"}, headers=h)
    assert r.status_code == 422
    d = _upload(client, h, case["id"], "extra.txt", "The plaintiff confirms dispatch on 3rd April 2024.")
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    v2 = _regen_timeline(client, h, case["id"])["version"]
    assert v2["version_number"] == 2
    ev2 = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=100").json()["events"]
    same = [e for e in ev2 if e["entry_key"] == rel["entry_key"]]
    assert same and same[0]["review_status"] == "CORRECTED"
    assert same[0]["normalized_date"] == "2024-03-01"
    # original intel untouched: correction lives in the override + entry
    db = TestSession()
    try:
        from app.db.models import ExtractedEvent
        src = db.query(ExtractedEvent).filter_by(id=rel["event_id"]).first()
        assert src.date_as_written != "1st March 2024"
    finally:
        db.close()


def test_timeline_filters_and_sort(client):
    h, case, _docs = _setup(client)
    _regen_timeline(client, h, case["id"])
    base = f"/api/v1/cases/{case['id']}/timeline/events"
    assert client.get(base + "?q=consignment&per_page=50").json()["total"] >= 2
    assert client.get(base + "?date_from=2024-01-01&per_page=50").json()["total"] >= 2
    assert client.get(base + "?date_to=2022-12-31&per_page=50").json()["total"] >= 1
    assert client.get(base + "?date_status=EXACT&per_page=50").json()["total"] >= 3
    desc = client.get(base + "?sort=desc&per_page=100").json()["events"]
    norms = [e["normalized_date"] or "~~~~" for e in desc]
    assert norms == sorted(norms, reverse=True)
    assert client.get(base + "?date_from=20xx").status_code == 422
    det = client.get(base + f"/{desc[0]['id']}").json()
    assert det["entry"]["id"] == desc[0]["id"]
    assert isinstance(det["related_claims"], list) and isinstance(det["related_evidence"], list)


def test_timeline_versions_idempotent_and_failure_safe(client):
    h, case, _docs = _setup(client)
    v1 = _regen_timeline(client, h, case["id"])["version"]
    again = _regen_timeline(client, h, case["id"])
    assert again.get("reused") is True and again["version"]["id"] == v1["id"]
    d = _upload(client, h, case["id"], "extra.txt",
                "The plaintiff confirms dispatch details were shared on 2nd April 2024.")
    assert _process(d["id"])["status"] == "COMPLETED"
    _extract(d["id"])
    db = TestSession()
    try:
        from app.db.models import ExtractedEvent
        for e in db.query(ExtractedEvent).filter_by(case_id=case["id"]).all():
            db.delete(e)
        db.commit()
    finally:
        db.close()
    _regen_timeline(client, h, case["id"], expected=(409,))
    vers = client.get(f"/api/v1/cases/{case['id']}/timeline/versions").json()["versions"]
    assert "FAILED" in {v["status"] for v in vers}
    db = TestSession()
    try:
        from app.db.models import TimelineVersion
        stored = db.get(TimelineVersion, v1["id"])
        assert stored is not None and stored.status in ("CURRENT", "STALE")
        live = db.query(TimelineVersion).filter(
            TimelineVersion.case_id == case["id"],
            TimelineVersion.status.in_(("CURRENT", "STALE"))).all()
        assert [v.id for v in live] == [v1["id"]]
    finally:
        db.close()


def test_timeline_stale_on_intel_review(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    _regen_timeline(client, h, case["id"])
    assert client.get(f"/api/v1/cases/{case['id']}/timeline/overview").json()["stale"] is False
    db = TestSession()
    try:
        from app.db.models import ExtractedEvent
        ev_id = db.query(ExtractedEvent).filter_by(case_id=case["id"]).first().id
    finally:
        db.close()
    r = client.patch(f"/api/v1/cases/{case['id']}/intelligence/events/{ev_id}",
                     json={"action": "accept"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/v1/cases/{case['id']}/timeline/overview").json()["stale"] is True
    # event reviews stale the timeline only; the evidence map does not consume events
    assert client.get(f"/api/v1/cases/{case['id']}/evidence/overview").json()["stale"] is False


# ---- schemas unit ----

def test_date_status_and_sort_helpers():
    from app.evidence.schemas import coverage_for, coverage_label, date_status_for, sort_key_for
    assert date_status_for("exact", "2024-03-12", "12th March 2024") == "EXACT"
    assert date_status_for("month", "2022-03", "March 2022") == "APPROXIMATE"
    assert date_status_for("year", "2021", "2021") == "APPROXIMATE"
    assert date_status_for("range", None, "March to May 2023") == "APPROXIMATE"
    assert date_status_for("relative", None, "last week") == "UNCERTAIN"
    assert date_status_for("unknown", None, "sometime") == "UNCERTAIN"
    assert date_status_for("exact", None, "") == "UNDATED"
    assert sort_key_for("2024-03-12") < sort_key_for("2024-03-15") < sort_key_for(None)
    assert sort_key_for("2021") < sort_key_for("2022-03")
    assert coverage_for([]) == "no_evidence"
    assert coverage_label("no_evidence") and "legal" not in coverage_label("supported").lower()


# ---- authorization + isolation ----

def test_evidence_timeline_authorization(client):
    from app.db.models import OrganizationMember, User
    h_owner, case, _docs = _setup(client)
    _regen_evidence(client, h_owner, case["id"])
    _regen_timeline(client, h_owner, case["id"])
    client.cookies.clear()
    _, h_b = register(client, "b@example.com", name="B")
    for url in (f"/api/v1/cases/{case['id']}/evidence/overview",
                f"/api/v1/cases/{case['id']}/evidence/map",
                f"/api/v1/cases/{case['id']}/timeline/overview",
                f"/api/v1/cases/{case['id']}/timeline/events"):
        assert client.get(url).status_code == 404, url
    assert client.post(f"/api/v1/cases/{case['id']}/evidence/regenerate", json={}, headers=h_b).status_code == 404
    assert client.post(f"/api/v1/cases/{case['id']}/timeline/regenerate", json={}, headers=h_b).status_code == 404
    db = TestSession()
    try:
        viewer = db.query(User).filter_by(email="b@example.com").first()
        db.add(OrganizationMember(organization_id=case["organization_id"], user_id=viewer.id, role="viewer"))
        db.commit()
        from app.db.models import EvidenceLink, TimelineEntry
        link_id = db.query(EvidenceLink).filter_by(case_id=case["id"]).first().id
        entry_id = db.query(TimelineEntry).filter_by(case_id=case["id"]).first().id
    finally:
        db.close()
    assert client.get(f"/api/v1/cases/{case['id']}/evidence/overview").status_code == 200
    for method, url in (
            ("POST", f"/api/v1/cases/{case['id']}/evidence/regenerate"),
            ("POST", f"/api/v1/cases/{case['id']}/timeline/regenerate"),
            ("PATCH", f"/api/v1/cases/{case['id']}/evidence/links/{link_id}"),
            ("PATCH", f"/api/v1/cases/{case['id']}/timeline/events/{entry_id}"),
            ("POST", f"/api/v1/cases/{case['id']}/evidence/links")):
        if method == "POST" and "links" in url and "regenerate" not in url:
            r = client.post(url, json={"claim_id": "x", "evidence_ref_id": "y"}, headers=h_b)
        elif method == "POST":
            r = client.post(url, json={}, headers=h_b)
        else:
            r = client.patch(url, json={"action": "accept"}, headers=h_b)
        assert r.status_code == 403, (method, url, r.status_code)


def test_evidence_timeline_cross_case_isolation(client):
    h, case, _docs = _setup(client)
    _regen_evidence(client, h, case["id"])
    _regen_timeline(client, h, case["id"])
    _org2, case2 = make_org_case(client, h)
    link_id = client.get(f"/api/v1/cases/{case['id']}/evidence/links?per_page=1").json()["links"][0]["id"]
    entry_id = client.get(f"/api/v1/cases/{case['id']}/timeline/events?per_page=1").json()["events"][0]["id"]
    assert client.patch(f"/api/v1/cases/{case2['id']}/evidence/links/{link_id}",
                            json={"action": "accept"}, headers=h).status_code == 404
    assert client.get(f"/api/v1/cases/{case2['id']}/timeline/events/{entry_id}").status_code == 404
    assert client.get(f"/api/v1/cases/{case2['id']}/evidence/overview").json()["version"] is None
    assert client.get(f"/api/v1/cases/{case2['id']}/timeline/overview").json()["version"] is None


def test_evidence_regenerate_without_intelligence_conflicts(client):
    user, headers = register(client)
    _ = user
    _org, case = make_org_case(client, headers)
    r = client.post(f"/api/v1/cases/{case['id']}/evidence/regenerate", json={}, headers=headers)
    assert r.status_code == 409
    r = client.post(f"/api/v1/cases/{case['id']}/timeline/regenerate", json={}, headers=headers)
    assert r.status_code == 409
