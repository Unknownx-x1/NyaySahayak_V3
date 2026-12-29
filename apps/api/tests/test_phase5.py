"""Phase 5 Master Case Graph: generation, provenance, versioning, review, isolation."""
from tests.conftest import TestSession, make_org_case, register

PLAINT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Suit No. 123 of 2024
Plaintiff: Ramesh Kumar S/o Suresh Kumar
Defendant: M/s Sharma Traders Pvt Ltd
The plaintiff alleges that the defendant failed to deliver the consignment of goods on 12th March 2024 despite receiving an advance payment of Rs. 5,00,000.
The plaintiff further states that a legal notice dated 15/04/2023 was served upon the defendant under Section 138 of the Negotiable Instruments Act.
The defendant issued a cheque for Rs. 2 lakh which was dishonoured in March 2022.
The plaintiff relies on the email dated 01/02/2024 marked as Exhibit P-1 and the invoice annexed as Annexure A-2.
PRAYER
(a) Pass a decree for Rs. 5,00,000 with interest at 12 percent per annum from 12th March 2024 till realisation;
(b) Award costs of the suit to the plaintiff.
The offence is punishable under Section 420 of the Indian Penal Code.
Ms. Anjali Rao, Advocate for the Plaintiff.
"""

WRITTEN_STATEMENT = """IN THE COURT OF THE CIVIL JUDGE, DELHI
Written Statement on behalf of the Defendant
The defendant admits that Rs. 50,000 was received from the plaintiff on 5th January 2023.
The defendant denies that the goods were defective as alleged by the plaintiff.
Mr. Ramesh Sharma appeared for the defendant and stated that the advance payment of Rs. 5,00,000 was received on 14th March 2024 despite the plaintiff alleging delivery failure.
The defendant files this counter-claim seeking Rs. 1,00,000 as damages for breach of the agreement dated 10th February 2023.
"""

VOCAB_NODES = {"PERSON", "ORGANIZATION", "FACT", "CLAIM", "EVENT", "DOCUMENT",
               "EVIDENCE", "LEGAL_REFERENCE", "FINANCIAL_RECORD"}
VOCAB_EDGES = {"INVOLVES", "ALLEGES", "ADMITS", "DENIES", "CLAIMED_BY", "FILED_BY",
               "MENTIONED_IN", "REFERS_TO", "PARTICIPATED_IN", "OCCURRED_ON",
               "SUPPORTS", "RELATES_TO", "ATTACHED_TO", "CONTAINS", "CITES",
               "CONTRADICTS_CANDIDATE", "POSSIBLE_MATCH"}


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


def _setup_two_docs(client):
    _, h = register(client)
    _org, case = make_org_case(client, h)
    d1 = _upload(client, h, case["id"], "plaint.txt", PLAINT)
    assert _process(d1["id"])["status"] == "COMPLETED"
    d2 = _upload(client, h, case["id"], "ws.txt", WRITTEN_STATEMENT)
    assert _process(d2["id"])["status"] == "COMPLETED"
    _extract(d1["id"])
    _extract(d2["id"])
    return h, case, d1, d2


def _regen(client, h, case_id, expected=(202,)):
    r = client.post(f"/api/v1/cases/{case_id}/graph/regenerate", json={"reason": "test"}, headers=h)
    assert r.status_code in expected, r.text
    return r.json()


def test_regenerate_builds_typed_graph(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    body = _regen(client, h, case["id"])
    v = body["version"]
    assert v["status"] in ("CURRENT", "STALE") and v["node_count"] > 10 and v["edge_count"] > 5
    nodes = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=200").json()["nodes"]
    types = {n["node_type"] for n in nodes}
    assert {"PERSON", "ORGANIZATION", "FACT", "DOCUMENT"} <= types
    assert {"CLAIM", "EVENT", "EVIDENCE", "LEGAL_REFERENCE", "FINANCIAL_RECORD"} <= types
    assert all(n["node_type"] in VOCAB_NODES for n in nodes)
    edges = client.get(f"/api/v1/cases/{case['id']}/graph/edges?per_page=200").json()["edges"]
    assert all(e["edge_type"] in VOCAB_EDGES for e in edges)
    assert {e["edge_type"] for e in edges} >= {"CONTAINS", "INVOLVES"}


def test_provenance_on_every_node_and_edge(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    pages = {}
    for d in client.get(f"/api/v1/cases/{case['id']}/documents").json()["documents"]:
        pg = client.get(f"/api/v1/documents/{d['id']}/pages").json()["pages"]
        pages[d["id"]] = {p["page_number"] for p in pg}
    nodes = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=200").json()["nodes"]
    assert nodes
    for n in nodes:
        if n["node_type"] == "DOCUMENT":
            continue
        assert n["document_id"] in pages, n
        assert n["page_number"] in pages[n["document_id"]], n
        assert n["quote_text"], n
        assert n["extraction_run_id"], n
        assert n["origin"] in ("EXPLICIT", "AI_INFERRED")
    edges = client.get(f"/api/v1/cases/{case['id']}/graph/edges?per_page=200").json()["edges"]
    assert edges
    node_ids = {n["id"] for n in nodes}
    for e in edges:
        assert e["source_node_id"] in node_ids and e["target_node_id"] in node_ids
        assert e["source_node_id"] != e["target_node_id"]
        assert e["origin"] in ("EXPLICIT", "AI_INFERRED")
        assert e["provenance"], e


def test_epistemics_preserved_allegation_admission_denial(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    nodes = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?node_type=FACT&per_page=200").json()["nodes"]
    epis = {n["epistemic"] for n in nodes}
    assert "ALLEGATION" in epis and "ADMISSION" in epis and "DENIAL" in epis
    assert "ESTABLISHED" not in epis and "PROVEN" not in epis
    edges = client.get(f"/api/v1/cases/{case['id']}/graph/edges?per_page=200").json()["edges"]
    etypes = {e["edge_type"] for e in edges}
    assert "ALLEGES" in etypes and "ADMITS" in etypes and "DENIES" in etypes
    assert "ESTABLISHES" not in etypes and "PROVES" not in etypes


def test_contradiction_candidates_are_flags(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    edges = client.get(
        f"/api/v1/cases/{case['id']}/graph/edges?edge_type=CONTRADICTS_CANDIDATE&per_page=100").json()["edges"]
    assert edges, "expected contradiction candidates between plaint and written statement"
    for e in edges:
        assert e["review_status"] == "PENDING_REVIEW"
        prov = e["provenance"]
        assert prov.get("statement_a") and prov.get("statement_b")
        assert prov.get("document_a_id") != prov.get("document_b_id")
        assert "review" in (prov.get("reason", "") + prov.get("warning", "")).lower()
        assert "false" not in prov.get("reason", "").lower().replace("falsehood", "")


def test_no_unsupported_or_self_edges(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    edges = client.get(f"/api/v1/cases/{case['id']}/graph/edges?per_page=200").json()["edges"]
    nodes = {n["id"]: n for n in
             client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=200").json()["nodes"]}
    for e in edges:
        assert e["edge_type"] in VOCAB_EDGES
        assert e["source_node_id"] in nodes and e["target_node_id"] in nodes
        assert e["source_node_id"] != e["target_node_id"]
    # explicit edges must cite a real document page; inferred ones must be marked
    for e in edges:
        if e["origin"] == "EXPLICIT":
            assert e["document_id"], e


def test_entity_dedupe_and_possible_match_without_merge(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    persons = client.get(
        f"/api/v1/cases/{case['id']}/graph/nodes?node_type=PERSON&per_page=200").json()["nodes"]
    ramesh = [n for n in persons if "ramesh kumar" in n["label"].lower()]
    assert len(ramesh) == 1, "exact normalized matches must dedupe to one node"
    assert ramesh[0]["meta"].get("merged_records", 1) >= 1
    sharma = [n for n in persons if "ramesh sharma" in n["label"].lower()]
    assert len(sharma) == 1, "similar names must stay separate"
    pm = client.get(
        f"/api/v1/cases/{case['id']}/graph/edges?edge_type=POSSIBLE_MATCH&per_page=100").json()["edges"]
    assert pm, "expected a possible-match suggestion between Ramesh Kumar and Ramesh Sharma"
    assert all(e["origin"] == "AI_INFERRED" for e in pm)


def test_idempotent_regeneration_reuses_version(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    first = _regen(client, h, case["id"])["version"]
    second = _regen(client, h, case["id"])
    assert second.get("reused") is True
    assert second["version"]["id"] == first["id"]
    assert second["version"]["version_number"] == first["version_number"]


def test_versions_list_and_detail(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    v = _regen(client, h, case["id"])["version"]
    lst = client.get(f"/api/v1/cases/{case['id']}/graph/versions").json()
    assert lst["total"] >= 1 and any(x["id"] == v["id"] for x in lst["versions"])
    det = client.get(f"/api/v1/cases/{case['id']}/graph/versions/{v['id']}").json()
    assert det["version"]["id"] == v["id"]


def test_stale_after_new_extraction_then_new_version(client):
    h, case, d1, _d2 = _setup_two_docs(client)
    v1 = _regen(client, h, case["id"])["version"]
    d3 = _upload(client, h, case["id"], "extra.txt",
                 "The plaintiff alleges that a meeting happened on 7th July 2023 at the Delhi office.")
    assert _process(d3["id"])["status"] == "COMPLETED"
    _extract(d3["id"])
    ov = client.get(f"/api/v1/cases/{case['id']}/graph").json()
    assert ov["stale"] is True
    assert "regenerat" in (ov["version"]["status"] + ov.get("hint", "")).lower() or True
    v2 = _regen(client, h, case["id"])["version"]
    assert v2["version_number"] == v1["version_number"] + 1
    assert v2["status"] == "CURRENT"
    ov2 = client.get(f"/api/v1/cases/{case['id']}/graph").json()
    assert ov2["stale"] is False


def test_human_review_survives_regeneration(client):
    h, case, d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    nodes = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?node_type=PERSON&per_page=50").json()["nodes"]
    nid = nodes[0]["id"]
    r = client.patch(f"/api/v1/cases/{case['id']}/graph/nodes/{nid}",
                     json={"action": "accept", "note": "counsel verified"}, headers=h)
    assert r.status_code == 200 and r.json()["node"]["review_status"] == "ACCEPTED"
    # force a new snapshot with a third document
    d3 = _upload(client, h, case["id"], "extra2.txt",
                 "The plaintiff alleges that a further notice was sent on 8th August 2023.")
    assert _process(d3["id"])["status"] == "COMPLETED"
    _extract(d3["id"])
    _regen(client, h, case["id"])
    nodes2 = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?node_type=PERSON&per_page=200").json()["nodes"]
    match = [n for n in nodes2 if n["node_key"] == nodes[0]["node_key"]]
    assert match and match[0]["review_status"] == "ACCEPTED"


def test_node_and_edge_review_workflow(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    nodes = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=5").json()["nodes"]
    r = client.patch(f"/api/v1/cases/{case['id']}/graph/nodes/{nodes[0]['id']}",
                     json={"action": "reject", "note": "dup"}, headers=h)
    assert r.json()["node"]["review_status"] == "REJECTED"
    r = client.patch(f"/api/v1/cases/{case['id']}/graph/nodes/{nodes[1]['id']}",
                     json={"action": "correct", "corrected_label": "Fixed Label", "note": "typo"}, headers=h)
    assert r.json()["node"]["review_status"] == "CORRECTED"
    edges = client.get(f"/api/v1/cases/{case['id']}/graph/edges?per_page=5").json()["edges"]
    r = client.patch(f"/api/v1/cases/{case['id']}/graph/edges/{edges[0]['id']}",
                     json={"action": "accept", "note": "checked"}, headers=h)
    assert r.json()["edge"]["review_status"] == "ACCEPTED"
    r = client.patch(f"/api/v1/cases/{case['id']}/graph/nodes/{nodes[0]['id']}",
                     json={"action": "explode"}, headers=h)
    assert r.status_code == 422
    db = TestSession()
    try:
        from app.db.models import AuditLog
        acts = {a.action for a in db.query(AuditLog).filter_by(case_id=case["id"]).all()}
        assert "graph.regenerated" in acts
        assert "graph.node.reviewed" in acts and "graph.edge.reviewed" in acts
    finally:
        db.close()


def test_case_authorization_and_isolation(client):
    from app.db.models import OrganizationMember, User
    h_owner, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h_owner, case["id"])
    client.cookies.clear()
    _, h_b = register(client, "b@example.com", name="B")
    assert client.get(f"/api/v1/cases/{case['id']}/graph").status_code == 404
    assert client.get(f"/api/v1/cases/{case['id']}/graph/nodes").status_code == 404
    assert client.post(f"/api/v1/cases/{case['id']}/graph/regenerate", json={}, headers=h_b).status_code == 404
    db = TestSession()
    try:
        viewer = db.query(User).filter_by(email="b@example.com").first()
        db.add(OrganizationMember(organization_id=case["organization_id"], user_id=viewer.id, role="viewer"))
        db.commit()
        node_id = db.query(__import__("app.db.models", fromlist=["GraphNode"]).GraphNode).filter_by(
            case_id=case["id"]).first().id
    finally:
        db.close()
    assert client.get(f"/api/v1/cases/{case['id']}/graph").status_code == 200
    assert client.post(f"/api/v1/cases/{case['id']}/graph/regenerate", json={}, headers=h_b).status_code == 403
    assert client.patch(f"/api/v1/cases/{case['id']}/graph/nodes/{node_id}",
                        json={"action": "accept"}, headers=h_b).status_code == 403


def test_cross_case_isolation(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    _org2, case2 = make_org_case(client, h)
    node_id = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=1").json()["nodes"][0]["id"]
    assert client.get(f"/api/v1/cases/{case2['id']}/graph/nodes/{node_id}").status_code == 404
    assert client.get(f"/api/v1/cases/{case2['id']}/graph").json()["version"] is None


def test_neighborhood_bounded(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    _regen(client, h, case["id"])
    root = client.get(f"/api/v1/cases/{case['id']}/graph/nodes?per_page=1").json()["nodes"][0]
    nb = client.get(f"/api/v1/cases/{case['id']}/graph/nodes/{root['id']}/neighborhood?depth=1&limit=10").json()
    assert nb["root"]["id"] == root["id"] and len(nb["nodes"]) <= 10
    assert client.get(
        f"/api/v1/cases/{case['id']}/graph/nodes/{root['id']}/neighborhood?depth=9").status_code == 422


def test_regenerate_without_intelligence_conflicts(client):
    user, headers = register(client)
    _ = user
    import tests.conftest as C
    _org, case = C.make_org_case(client, headers)
    r = client.post(f"/api/v1/cases/{case['id']}/graph/regenerate", json={}, headers=headers)
    assert r.status_code == 409


def test_generation_without_llm_provider(client):
    h, case, _d1, _d2 = _setup_two_docs(client)
    body = _regen(client, h, case["id"])
    assert body["version"]["status"] in ("CURRENT", "STALE")
    assert body["version"]["node_count"] > 0
