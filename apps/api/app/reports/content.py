"""Phase 10 report content builder.

Turns a frozen snapshot + config into an ordered block list consumed by both
renderers, so PDF and DOCX always carry the same sections in the same order
with the same provenance. No new facts are created here; summaries are plain
counts labelled as computed.
"""
from __future__ import annotations


def _txt(v, limit: int = 0) -> str:
    s = "" if v is None else str(v)
    s = " ".join(s.split())
    return s[:limit] + "…" if limit and len(s) > limit else s


def _doc_page(item: dict) -> str:
    doc = item.get("document") or ""
    page = item.get("page")
    if doc and page:
        return f"{doc} · p.{page}"
    return doc or (f"p.{page}" if page else "—")


def _review_tag(review: str) -> str:
    return f"[review: {review}]" if review else ""


def build_blocks(snapshot: dict, config: dict, meta: dict) -> list[dict]:
    """Blocks: {kind: h1|h2|p|bullets|table|record|warning, ...}."""
    from app.reports.types import SECTION_LABELS
    blocks: list[dict] = []
    detail = config.get("source_detail", "standard")
    full = detail == "full"
    _ = full
    def quote_of(item: dict) -> str:
        if detail == "compact":
            return ""
        q = _txt(item.get("quote") or "")
        if full:
            return q
        return _txt(q, 280)

    for key in config.get("sections", []):
        label = SECTION_LABELS.get(key, key)
        blocks.append({"kind": "h1", "text": label})
        fn = _BUILDERS.get(key)
        if fn is None:
            blocks.append({"kind": "p", "text": "Section unavailable."})
            continue
        fn(blocks, snapshot, config, quote_of)
    return blocks


def _sec_case_overview(b, snap, cfg, q):
    c = snap.get("case", {})
    b.append({"kind": "record", "rows": [
        ("Case", _txt(c.get("title"))),
        ("Case number", _txt(c.get("case_number")) or "—"),
        ("Type / status", f"{c.get('case_type','')} / {c.get('status','')}"),
        ("Court", _txt(c.get("court")) or "—"),
        ("Jurisdiction", _txt(c.get("jurisdiction")) or "—"),
        ("Opened", c.get("created_at") or "—"),
        ("Snapshot fingerprint", (snap.get("fingerprint") or "")[:16] + "…"),
    ]})
    if c.get("description"):
        b.append({"kind": "p", "text": _txt(c["description"], 1500)})


def _sec_parties(b, snap, cfg, q):
    parties = snap.get("parties", [])
    if not parties:
        b.append({"kind": "p", "text": "No parties recorded."})
        return
    b.append({"kind": "table", "headers": ["Name", "Role", "Contact", "Notes"],
              "rows": [[_txt(p.get("name")), _txt(p.get("party_type")),
                        _txt(p.get("contact")), _txt(p.get("notes"), 120)] for p in parties]})


def _sec_case_background(b, snap, cfg, q):
    facts = snap.get("facts", [])
    b.append({"kind": "p", "text": f"Computed summary: {len(facts)} extracted fact(s) in this report. "
            "Each fact below carries its epistemic label; allegations are not findings."})
    for f in facts:
        b.append({"kind": "record", "rows": [
            ("Fact", _txt(f.get("text"), 600)),
            ("Epistemic", f"{f.get('epistemic','')} — {'charge/allegation, not a finding' if f.get('epistemic') == 'ALLEGATION' else 'as recorded'}"),
            ("Attributed to", _txt(f.get("attributed_to")) or "—"),
            ("Source", _doc_page(f)),
            ("Review", f"{f.get('review','')} {('— ' + _txt(f.get('reviewer_note'), 200)) if f.get('reviewer_note') else ''}".strip()),
        ]})
        if q(f):
            b.append({"kind": "p", "text": f"Quote: “{q(f)}”"})


def _sec_facts_only(b, snap, cfg, q):
    facts = snap.get("facts", [])
    if not facts:
        b.append({"kind": "p", "text": "No extracted facts in this report."})
    for f in facts:
        b.append({"kind": "record", "rows": [
            ("Fact", _txt(f.get("text"), 600)),
            ("Epistemic", f"{f.get('epistemic','')} — {'charge/allegation, not a finding' if f.get('epistemic') == 'ALLEGATION' else 'as recorded'}"),
            ("Attributed to", _txt(f.get("attributed_to")) or "—"),
            ("Source", _doc_page(f)),
            ("Review", f"{f.get('review','')} {('— ' + _txt(f.get('reviewer_note'), 200)) if f.get('reviewer_note') else ''}".strip()),
        ]})
        if q(f):
            b.append({"kind": "p", "text": f"Quote: “{q(f)}”"})


def _sec_documents(b, snap, cfg, q):
    docs = snap.get("documents", [])
    b.append({"kind": "table", "headers": ["Document", "Category", "Pages", "Status", "Checksum"],
              "rows": [[_txt(d.get("filename")), _txt(d.get("category")),
                        str(d.get("pages") or "—"), _txt(d.get("status")),
                        (_txt(d.get("checksum"))[:12] + "…") if d.get("checksum") else "—"] for d in docs]})
    for d in docs:
        if d.get("error"):
            b.append({"kind": "warning", "text": f"{d.get('filename')}: {_txt(d['error'], 300)}"})


def _sec_exec_summary(b, snap, cfg, q):
    n_docs = len(snap.get("documents", []))
    n_facts = len(snap.get("facts", []))
    n_claims = len(snap.get("claims", []))
    n_links = len(snap.get("evidence_map", {}).get("links", []))
    n_events = len(snap.get("timeline", {}).get("entries", []))
    n_res = len(snap.get("research", []))
    n_checks = len(snap.get("citations", []))
    n_sims = len(snap.get("simulations", []))
    accepted = sum(1 for c in snap.get("claims", []) if c.get("review") in ("ACCEPTED", "CORRECTED"))
    b.append({"kind": "p", "text": (
        f"Computed summary (counts only, not conclusions): {n_docs} document(s); "
        f"{n_facts} fact(s); {n_claims} claim(s), of which {accepted} human-reviewed; "
        f"{n_links} evidence link(s); {n_events} timeline event(s); {n_res} research report(s); "
        f"{n_checks} citation check(s); {n_sims} courtroom simulation(s). "
        "See each section for sources, review status and uncertainty.")})
    for w in snap.get("warnings", []):
        b.append({"kind": "warning", "text": _txt(w, 500)})


def _sec_claims(b, snap, cfg, q):
    claims = snap.get("claims", [])
    if not claims:
        b.append({"kind": "p", "text": "No claims in this report."})
        return
    for c in claims:
        b.append({"kind": "record", "rows": [
            ("Claim", _txt(c.get("title"))),
            ("Detail", _txt(c.get("description"), 800)),
            ("Claimant / opposing", f"{_txt(c.get('claimant')) or '—'} / {_txt(c.get('opposing')) or '—'}"),
            ("Kind / relief", f"{c.get('kind','')} / {_txt(c.get('relief'), 300) or '—'}"),
            ("Source", _doc_page(c)),
            ("Review", f"{c.get('review','')} {('— ' + _txt(c.get('reviewer_note'), 200)) if c.get('reviewer_note') else ''}".strip()),
        ]})
        for sq in (c.get("supporting_quotes") or [])[:2]:
            b.append({"kind": "p", "text": f"Supporting quote: “{_txt(sq, 400)}”"})
        if q(c):
            b.append({"kind": "p", "text": f"Quote: “{q(c)}”"})


def _sec_issues(b, snap, cfg, q):
    found: list[str] = []
    for s in snap.get("simulations", []):
        for sec_key in ("unresolved_questions", "further_research"):
            for item in (s.get("report_sections", {}).get(sec_key) or []):
                t = item if isinstance(item, str) else item.get("title", item.get("question", str(item)))
                if _txt(t):
                    found.append(_txt(t, 300))
    for c in snap.get("citations", []):
        if c.get("overall") not in ("VERIFIED",):
            found.append(f"Citation {c.get('id','')[:8]} stands at {c.get('overall')} — verify before relying.")
    if not found:
        b.append({"kind": "p", "text": "No open issues recorded in the assembled snapshot."})
        return
    b.append({"kind": "bullets", "items": found[:40]})


def _sec_evidence_inventory(b, snap, cfg, q):
    items = snap.get("evidence_items", [])
    if not items:
        b.append({"kind": "p", "text": "No evidence references in this report."})
        return
    b.append({"kind": "table", "headers": ["Exhibit", "Description", "Source", "Presence", "Review"],
              "rows": [[_txt(i.get("exhibit")) or "—", _txt(i.get("description"), 160),
                        _doc_page(i), _txt(i.get("presence")), _txt(i.get("review"))] for i in items]})
    for r in snap.get("financials", [])[:20]:
        b.append({"kind": "record", "rows": [
            ("Amount", f"{_txt(r.get('amount'))} {r.get('currency','')}"),
            ("Payer / payee", f"{_txt(r.get('payer')) or '—'} / {_txt(r.get('payee')) or '—'}"),
            ("Source", _doc_page(r)),
            ("Review", _txt(r.get("review"))),
        ]})


def _sec_mapping(b, snap, cfg, q):
    m = snap.get("evidence_map", {})
    links = m.get("links", [])
    b.append({"kind": "p", "text": f"Evidence map version {m.get('version') or '—'} ({m.get('status','')}). "
            f"{len(links)} link(s) in this report. AI-suggested links are candidates only."})
    for ln in links:
        b.append({"kind": "record", "rows": [
            ("Claim", _txt(ln.get("claim"), 300)),
            ("Relationship", ln.get("relationship", "")),
            ("Origin", f"{ln.get('origin','')} — {'human decision' if ln.get('review') in ('ACCEPTED','CORRECTED') else 'requires human review'}"),
            ("Evidence", f"{_txt(ln.get('document')) or '—'}{(' · p.' + str(ln.get('page'))) if ln.get('page') else ''}"),
            ("Review", f"{ln.get('review','')} {('— ' + _txt(ln.get('reviewer_note'), 200)) if ln.get('reviewer_note') else ''}".strip()),
        ]})
        if q({"quote": ln.get("quote")}):
            b.append({"kind": "p", "text": f"Quote: “{q({'quote': ln.get('quote')})}”"})


def _sec_contradictions(b, snap, cfg, q):
    items = snap.get("contradictions", [])
    if not items:
        b.append({"kind": "p", "text": "No contradiction candidates in this report."})
        return
    for c in items:
        b.append({"kind": "record", "rows": [
            ("A", f"{_txt(c.get('statement_a'), 400)} ({_txt(c.get('document_a')) or '—'}{(', p.' + str(c.get('page_a'))) if c.get('page_a') else ''})"),
            ("B", f"{_txt(c.get('statement_b'), 400)} ({_txt(c.get('document_b')) or '—'}{(', p.' + str(c.get('page_b'))) if c.get('page_b') else ''})"),
            ("Reason", _txt(c.get("reason"), 400)),
            ("Review", f"{c.get('review','')} — candidate only, both statements preserved"),
        ]})


def _sec_timeline(b, snap, cfg, q):
    t = snap.get("timeline", {})
    entries = t.get("entries", [])
    b.append({"kind": "p", "text": f"Timeline version {t.get('version') or '—'} ({t.get('status','')}). "
            f"{len(entries)} event(s). Dates use the original expression plus precision; uncertain dates are never silently normalized."})
    for e in entries:
        b.append({"kind": "record", "rows": [
            ("Event", _txt(e.get("description"), 400)),
            ("Date as written", _txt(e.get("date_as_written")) or "—"),
            ("Normalized", f"{e.get('normalized_date') or '—'} (precision: {e.get('precision','')}, status: {e.get('date_status','')})"),
            ("Source", _doc_page(e)),
            ("Review", _txt(e.get("review"))),
        ]})
    for c in t.get("conflicts", []):
        stmts = "; ".join(_txt(s, 200) for s in (c.get("statements") or []))
        b.append({"kind": "warning", "text": f"Date conflict ({c.get('review','')}): {_txt(c.get('reason'), 300)} — {stmts}"})


def _sec_graph(b, snap, cfg, q):
    g = snap.get("graph", {})
    b.append({"kind": "p", "text": f"Graph version {g.get('version') or '—'} ({g.get('status','')}). "
            f"Computed summary: {g.get('node_count', 0)} node(s), {g.get('edge_count', 0)} edge(s)."})
    if g.get("nodes"):
        b.append({"kind": "table", "headers": ["Node", "Type", "Review"],
                  "rows": [[_txt(n.get("label"), 120), _txt(n.get("type")), _txt(n.get("review"))] for n in g["nodes"][:60]]})
    if g.get("edges"):
        b.append({"kind": "table", "headers": ["From", "Relation", "To", "Review"],
                  "rows": [[_txt(e.get("from"), 100), _txt(e.get("type")), _txt(e.get("to"), 100), _txt(e.get("review"))] for e in g["edges"][:60]]})


def _authority_block(b, a: dict, q):
    kind = a.get("kind", "")
    rows = [("Authority", _txt(a.get("title"), 300)), ("Kind", kind)]
    if kind == "judgment":
        rows += [("Court", _txt(a.get("court")) or "—"),
                 ("Citation", _txt(a.get("citation")) or "—"),
                 ("Date", _txt(a.get("date")) or "—"),
                 ("Source", _txt(a.get("source_url")) or "—")]
    elif kind == "statute":
        rows += [("Year / status", f"{a.get('year') or '—'} / {a.get('status','')}")]
    elif kind == "provision":
        rows += [("Section", _txt(a.get("section")) or "—"),
                 ("Effective", f"{a.get('effective_from') or '—'} to {a.get('effective_to') or '—'}")]
        if a.get("text"):
            rows.append(("Text", _txt(a.get("text"), 500)))
    if a.get("is_fixture"):
        rows.append(("Fixture", "YES — development fixture, not a legal authority"))
    if a.get("note"):
        rows.append(("Note", _txt(a.get("note"), 300)))
    rows.append(("Provenance", a.get("provenance", "saved external authority")))
    b.append({"kind": "record", "rows": rows})


def _sec_statutes(b, snap, cfg, q):
    auths = [a for a in snap.get("saved_authorities", []) if a.get("kind") in ("statute", "provision")]
    if not auths:
        b.append({"kind": "p", "text": "No saved statutes or provisions in this report. Statutory versions below come from the research record, not from model memory."})
    for a in auths:
        _authority_block(b, a, q)


def _sec_judgments(b, snap, cfg, q):
    auths = [a for a in snap.get("saved_authorities", []) if a.get("kind") == "judgment"]
    if not auths:
        b.append({"kind": "p", "text": "No saved judgments in this report."})
    for a in auths:
        _authority_block(b, a, q)


def _sec_research(b, snap, cfg, q):
    reps = snap.get("research", [])
    if not reps:
        b.append({"kind": "p", "text": "No legal research reports in this report."})
    for r in reps:
        b.append({"kind": "h2", "text": f"Research: {_txt(r.get('question'), 200) or '(untitled query)'}"})
        b.append({"kind": "p", "text": _txt(r.get("synthesis"), 2000) or "No synthesis recorded."})
        for c in (r.get("citations") or [])[:20]:
            meta = c.get("meta", {}) if isinstance(c, dict) else {}
            b.append({"kind": "p", "text": f"[{c.get('source_ref','?')}] {_txt(c.get('title'), 200)} — “{_txt(c.get('quote'), 300)}”"})
            if meta.get("is_fixture"):
                b.append({"kind": "warning", "text": "Fixture-backed citation — not a legal authority."})
        for g in (r.get("gaps") or []):
            b.append({"kind": "warning", "text": f"Research gap: {_txt(g, 300)}"})
        for lim in (r.get("limitations") or []):
            b.append({"kind": "p", "text": f"Limitation: {_txt(lim, 300)}"})


def _sec_citations(b, snap, cfg, q):
    checks = snap.get("citations", [])
    if not checks:
        b.append({"kind": "p", "text": "No citation checks in this report."})
    for c in checks:
        dims = c.get("dimensions", {})
        b.append({"kind": "record", "rows": [
            ("Submitted", _txt(c.get("submitted"), 400) or "—"),
            ("Proposition", _txt(c.get("proposition"), 400) or "—"),
            ("Overall", f"{c.get('overall','')} (human review: {c.get('review','')})"),
            ("Fixture-backed", "YES — fixture, not an authority" if c.get("fixture_backed") else "no"),
        ]})
        for dim, res in dims.items():
            b.append({"kind": "p", "text": f"{dim}: {res.get('outcome','')} — {_txt(res.get('explanation'), 300)}"})


def _sec_arena(b, snap, cfg, q):
    sims = snap.get("simulations", [])
    if not sims:
        b.append({"kind": "p", "text": "No courtroom simulations in this report."})
    for s in sims:
        b.append({"kind": "h2", "text": f"Simulation: {_txt(s.get('title'), 200) or s.get('sim_type','')} ({s.get('status','')})"})
        b.append({"kind": "p", "text": "Simulation — not a judicial outcome. Findings below are split into source-grounded and hypothetical."})
        for f in s.get("findings", []):
            tag = "HYPOTHETICAL — preparation possibility, not a fact" if f.get("hypothetical") else f"finding ({f.get('verification','')})"
            b.append({"kind": "record", "rows": [
                ("Agent", _txt(f.get("agent"))),
                ("Point", _txt(f.get("title"), 300)),
                ("Detail", _txt(f.get("detail"), 600)),
                ("Status", tag),
            ]})
        for key, items in (s.get("report_sections", {}) or {}).items():
            if not items:
                continue
            b.append({"kind": "p", "text": f"{key.replace('_', ' ')}:"})
            seq = items if isinstance(items, list) else [items]
            b.append({"kind": "bullets", "items": [_txt(i if isinstance(i, str) else i.get("title", i.get("question", str(i))), 300) for i in seq][:15]})


def _sec_gaps(b, snap, cfg, q):
    gaps: list[str] = []
    linked = {ln.get("claim_id") for ln in snap.get("evidence_map", {}).get("links", [])}
    for c in snap.get("claims", []):
        if c.get("id") not in linked:
            gaps.append(f"Claim without mapped evidence: {_txt(c.get('title'), 200)}")
    for r in snap.get("research", []):
        for g in (r.get("gaps") or []):
            gaps.append(f"Research gap: {_txt(g, 250)}")
    if not gaps:
        b.append({"kind": "p", "text": "No evidence gaps recorded in the assembled snapshot."})
    else:
        b.append({"kind": "bullets", "items": gaps[:40]})


def _sec_unresolved(b, snap, cfg, q):
    items: list[str] = []
    for c in snap.get("citations", []):
        if c.get("overall") not in ("VERIFIED",):
            items.append(f"Citation {c.get('id','')[:8]}: {c.get('overall')} — {_txt(c.get('proposition'), 200)}")
    for s in snap.get("simulations", []):
        for uq in (s.get("report_sections", {}).get("unresolved_questions") or []):
            items.append(_txt(uq if isinstance(uq, str) else uq.get("title", uq.get("question", str(uq))), 250))
    if not items:
        b.append({"kind": "p", "text": "No unresolved questions recorded in the assembled snapshot."})
    else:
        b.append({"kind": "bullets", "items": items[:40]})


def _sec_further(b, snap, cfg, q):
    items: list[str] = []
    for s in snap.get("simulations", []):
        for fr in (s.get("report_sections", {}).get("further_research") or []):
            items.append(_txt(fr if isinstance(fr, str) else fr.get("title", str(fr)), 250))
        for cq in (s.get("report_sections", {}).get("client_questions") or []):
            items.append("Clarify with client: " + _txt(cq if isinstance(cq, str) else str(cq), 250))
    if snap.get("excluded_unreviewed"):
        items.append("Unreviewed material was excluded from this report — review it in the workspace and regenerate if needed.")
    if not items:
        b.append({"kind": "p", "text": "No further-preparation items recorded in the assembled snapshot."})
    else:
        b.append({"kind": "bullets", "items": items[:40]})


def _sec_source_index(b, snap, cfg, q):
    rows = []
    for d in snap.get("documents", []):
        rows.append([_txt(d.get("filename"), 120), "uploaded document",
                     f"{d.get('pages') or '—'} pages", _txt(d.get("status"))])
    for a in snap.get("saved_authorities", []):
        rows.append([_txt(a.get("title"), 120), f"external authority ({a.get('kind')})",
                     "fixture" if a.get("is_fixture") else "record", _txt(a.get("note"), 60) or "—"])
    b.append({"kind": "table", "headers": ["Source", "Kind", "Extent", "Note"], "rows": rows})


def _sec_limitations(b, snap, cfg, q):
    from app.reports.types import DISCLAIMER
    b.append({"kind": "p", "text": DISCLAIMER})
    b.append({"kind": "bullets", "items": [
        "Unreviewed material is labelled and, by default, excluded.",
        "AI-suggested evidence links are candidates, not findings.",
        "Fixture-backed authorities are development data, not law.",
        "Simulated courtroom material never predicts a judicial outcome.",
        f"Source fingerprint at generation: {(snap.get('fingerprint') or '')[:16]}…",
    ]})


_BUILDERS = {
    "case_overview": _sec_case_overview,
    "parties": _sec_parties,
    "case_background": _sec_case_background,
    "document_inventory": _sec_documents,
    "executive_summary": _sec_exec_summary,
    "extracted_facts": _sec_facts_only,
    "claims": _sec_claims,
    "issues": _sec_issues,
    "evidence_inventory": _sec_evidence_inventory,
    "claim_evidence_mapping": _sec_mapping,
    "contradictions": _sec_contradictions,
    "timeline": _sec_timeline,
    "graph_summary": _sec_graph,
    "statutes": _sec_statutes,
    "judgments": _sec_judgments,
    "research_findings": _sec_research,
    "citation_verification": _sec_citations,
    "arena_findings": _sec_arena,
    "evidence_gaps": _sec_gaps,
    "unresolved_questions": _sec_unresolved,
    "further_preparation": _sec_further,
    "source_index": _sec_source_index,
    "limitations": _sec_limitations,
}
