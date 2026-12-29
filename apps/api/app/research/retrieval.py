"""Hybrid legal retrieval: exact metadata + FTS + keyword + vector + authority.

Semantic similarity is never treated as legal relevance: every hit carries a
`matched_on` explanation and authority metadata, and ranking never presents a
score as binding force.
"""
import re
from dataclasses import dataclass, field


def _is_pg(db) -> bool:
    try:
        return db.bind.dialect.name == "postgresql"
    except Exception:
        return False


STOP = frozenset("a an and are as at be but by can did do does for from had has have her his how i if in into is it its of on or our said say says shall should so such than that the their them then there these they this to was were what when where which who will with within would your you we he she me us vs v s".split())


def tokens(q: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+(?:[./-][a-z0-9]+)*", (q or "").lower())
            if t not in STOP and len(t) > 1][:12]


@dataclass
class LegalHit:
    key: str
    kind: str  # statute|provision|judgment|paragraph|proposition
    text: str
    title: str
    meta: dict = field(default_factory=dict)
    methods: list[str] = field(default_factory=list)
    matched_on: list[str] = field(default_factory=list)
    rrf: float = 0.0
    score: float = 0.0


def _authority_bonus(hit: LegalHit) -> float:
    lvl = (hit.meta.get("court_level") or "")
    src = (hit.meta.get("source_type") or "")
    ver = (hit.meta.get("verification_status") or "")
    b = 0.0
    if lvl == "SUPREME_COURT":
        b += 0.08
    elif lvl == "HIGH_COURT":
        b += 0.04
    if src == "official":
        b += 0.03
    if ver == "VERIFIED":
        b += 0.03
    return b


def search_statutes(db, query: str, filters: dict | None = None,
                    limit: int = 20) -> list[LegalHit]:
    from sqlalchemy import or_
    from app.db.models import Statute
    filters = filters or {}
    q = db.query(Statute)
    if filters.get("year"):
        q = q.filter(Statute.year == filters["year"])
    if filters.get("act_number"):
        q = q.filter(Statute.act_number.ilike(f"%{filters['act_number']}%"))
    if filters.get("status"):
        q = q.filter(Statute.status == filters["status"])
    if query.strip():
        like = f"%{query.strip()}%"
        q = q.filter(or_(Statute.title.ilike(like), Statute.short_title.ilike(like),
                         Statute.act_number.ilike(like)))
    rows = q.order_by(Statute.year.desc()).limit(limit).all()
    return [LegalHit(key=f"statute:{r.id}", kind="statute",
                     text=f"{r.title} ({r.act_number}, {r.year or 'n.d.'}) — {r.status}",
                     title=r.title,
                     meta={"id": r.id, "short_title": r.short_title, "year": r.year,
                           "status": r.status, "official_source_url": r.official_source_url,
                           "is_fixture": r.is_fixture,
                           "verification": "FIXTURE — not a legal authority" if r.is_fixture else r.status},
                     methods=["metadata"], matched_on=["title/number filter"]) for r in rows]


def search_provisions(db, query: str, filters: dict | None = None,
                      limit: int = 20) -> list[LegalHit]:
    from sqlalchemy import func, or_
    from app.db.models import Statute, StatutoryProvision
    filters = filters or {}
    q = db.query(StatutoryProvision, Statute).join(Statute, StatutoryProvision.statute_id == Statute.id)
    if filters.get("statute_ref"):
        ref = filters["statute_ref"]
        q = q.filter(or_(Statute.short_title == ref, Statute.title.ilike(f"%{ref}%"),
                         Statute.source_doc_ref == "fixture:" + ref))
    if filters.get("section"):
        q = q.filter(StatutoryProvision.section_number == filters["section"])
    if query.strip() and not filters.get("section"):
        like = f"%{query.strip()}%"
        if _is_pg(db):
            plaint = re.sub(r"[^\w\s]", " ", query)[:300]
            if plaint.strip():
                tsq = func.plainto_tsquery("english", plaint)
                rank = func.ts_rank(StatutoryProvision.tsv, tsq)
                scored = q.filter(StatutoryProvision.tsv.op("@@")(tsq)).order_by(
                    rank.desc()).limit(limit).all()
                if scored:
                    return [_prov_hit(p, s, ["fts"], ["full-text match"]) for p, s in scored]
        q = q.filter(or_(StatutoryProvision.heading.ilike(like),
                         StatutoryProvision.provision_text.ilike(like),
                         StatutoryProvision.section_number.ilike(like)))
    rows = q.limit(limit).all()
    return [_prov_hit(p, s, ["keyword" if query.strip() else "metadata"],
                      ["section/metadata" if not query.strip() else "keyword match"]) for p, s in rows]


def _prov_hit(p, s, methods, matched_on) -> LegalHit:
    return LegalHit(
        key=f"provision:{p.id}", kind="provision",
        text=f"{s.short_title or s.title} s.{p.section_number} — {p.heading}\n{(p.provision_text or '')[:600]}",
        title=f"{s.short_title or s.title} s.{p.section_number}",
        meta={"id": p.id, "statute_id": s.id, "statute_title": s.title,
              "section": p.section_number, "heading": p.heading,
              "effective_from": p.effective_from, "effective_to": p.effective_to,
              "verification_status": p.verification_status,
              "official_source_ref": p.official_source_ref, "is_fixture": p.is_fixture,
              "quote": (p.provision_text or "")[:500]},
        methods=methods, matched_on=matched_on)


def search_judgments(db, query: str, filters: dict | None = None,
                     limit: int = 20, vec: list[float] | None = None,
                     model_id: str = "none", dim: int = 0) -> list[LegalHit]:
    """All search modes in one path: exact citation/title, FTS, keyword, vector."""
    from sqlalchemy import func
    from app.db.models import Judgment
    filters = filters or {}
    hits: dict[str, LegalHit] = {}

    def add(hit: LegalHit, method: str, why: str):
        cur = hits.get(hit.key)
        if cur is None:
            hit.methods.append(method)
            hit.matched_on.append(why)
            hits[hit.key] = hit
        elif method not in cur.methods:
            cur.methods.append(method)
            cur.matched_on.append(why)

    base = db.query(Judgment)
    if filters.get("court"):
        base = base.filter(Judgment.court.ilike(f"%{filters['court']}%"))
    if filters.get("court_level"):
        base = base.filter(Judgment.court_level == filters["court_level"])
    if filters.get("date_from"):
        base = base.filter(Judgment.judgment_date >= filters["date_from"])
    if filters.get("date_to"):
        base = base.filter(Judgment.judgment_date <= filters["date_to"])
    if filters.get("statute"):
        base = base.filter(Judgment.statutes_cited.as_string().ilike(f"%{filters['statute']}%")) \
            if False else base  # JSON search below in python for sqlite portability
    if filters.get("verification_status"):
        base = base.filter(Judgment.verification_status == filters["verification_status"])
    rows = base.all()
    if filters.get("statute"):
        # JSON containment differs per dialect; filter in Python for portability.
        needle = filters["statute"].lower()
        rows = [r for r in rows if needle in " ".join(r.statutes_cited or []).lower()]

    q = (query or "").strip()
    ql = q.lower()
    # 1. exact citation / case-name / case-number
    if q:
        for r in rows:
            hay = " ".join([r.neutral_citation or "", r.reported_citation or "",
                            r.case_number or ""]).lower()
            if ql and ql in hay:
                add(_judgment_hit(r), "citation", "exact citation/case-number match")
            elif ql and ql in (r.case_title or "").lower():
                add(_judgment_hit(r), "title", "case-title match")
            elif filters.get("provision") and any(
                    filters["provision"].lower() in s.lower() for s in (r.statutes_cited or [])):
                add(_judgment_hit(r), "provision", "cites the requested statutory provision")
    elif filters:
        for r in rows[:limit]:
            add(_judgment_hit(r), "filter", "matches the selected court/date filters")
    # 2. FTS (pg) over title + text
    if q and _is_pg(db):
        from app.db.models import Judgment as J
        tsq = func.plainto_tsquery("english", re.sub(r"[^\w\s]", " ", q)[:300])
        rank = func.ts_rank(J.tsv, tsq)
        fq = db.query(J).filter(J.tsv.op("@@")(tsq))
        if filters.get("court_level"):
            fq = fq.filter(J.court_level == filters["court_level"])
        for r in fq.order_by(rank.desc()).limit(limit).all():
            add(_judgment_hit(r), "fts", "full-text match")
    # 3. keyword fallback (all dialects)
    if q and len(hits) < limit:
        toks = tokens(q)
        scored = []
        for r in rows:
            hay = ((r.case_title or "") + " " + (r.full_text or "")).lower()
            cov = sum(1 for t in toks if t in hay) / len(toks) if toks else 0
            if ql in (r.case_title or "").lower():
                cov = max(cov, 0.6)
            if cov >= 0.3:
                scored.append((cov, r))
        scored.sort(reverse=True, key=lambda t: t[0])
        for cov, r in scored[:limit]:
            add(_judgment_hit(r), "keyword", f"keyword overlap ({cov:.2f})")
    # 4. vector (pg only, prefiltered by model)
    if vec and _is_pg(db) and dim:
        from app.db.models import Judgment as J, LegalDocumentEmbedding
        dist = LegalDocumentEmbedding.embedding.cosine_distance(vec)
        vrows = (db.query(J).join(LegalDocumentEmbedding,
                                  LegalDocumentEmbedding.owner_id == J.id)
                 .filter(LegalDocumentEmbedding.owner_kind == "judgment",
                         LegalDocumentEmbedding.model == model_id,
                         LegalDocumentEmbedding.dim == dim)
                 .order_by(dist).limit(limit).all())
        for r in vrows:
            add(_judgment_hit(r), "vector", "semantic similarity (not legal relevance)")
    # 5. semantic-ish issue search over propositions when nothing matched
    if q and not hits:
        for p in search_propositions(db, q, limit=limit):
            hits[p.key] = p
    ranked = sorted(hits.values(), key=lambda h: (len(h.methods), _authority_bonus(h)),
                    reverse=True)[:limit]
    for h in ranked:
        h.score = round(0.5 + 0.1 * len(h.methods) + _authority_bonus(h), 4)
        h.rrf = float(len(h.methods))
    # paragraph-level hits for the top judgments
    out = list(ranked)
    if q:
        for h in ranked[:5]:
            for ph in search_paragraphs(db, h.meta.get("id", ""), q, limit=2):
                out.append(ph)
    # proposition-oriented hits
    if q:
        out.extend(search_propositions(db, q, limit=3))
    return out[:limit * 2]


def _judgment_hit(r) -> LegalHit:
    excerpt = ((r.full_text or "")[:400]).strip()
    return LegalHit(
        key=f"judgment:{r.id}", kind="judgment",
        text=f"{r.case_title} — {r.court} ({r.judgment_date or 'date unknown'})\n{excerpt}",
        title=r.case_title,
        meta={"id": r.id, "court": r.court, "court_level": r.court_level,
              "bench": r.bench, "case_number": r.case_number,
              "judgment_date": r.judgment_date,
              "neutral_citation": r.neutral_citation,
              "reported_citation": r.reported_citation,
              "statutes_cited": r.statutes_cited or [],
              "source_url": r.source_url, "source_type": r.source_type,
              "verification_status": r.verification_status,
              "verification_note": r.verification_note,
              "is_fixture": r.is_fixture,
              "quote": (r.full_text or "")[:500]})


def search_paragraphs(db, judgment_id: str, query: str, limit: int = 5) -> list[LegalHit]:
    from app.db.models import Judgment, JudgmentParagraph
    if not judgment_id:
        return []
    rows = db.query(JudgmentParagraph).filter_by(judgment_id=judgment_id).all()
    # Paragraph hits inherit the parent judgment's identity and fixture flag:
    # a paragraph from a fixture judgment is fixture data, never an authority.
    parent = db.get(Judgment, judgment_id)
    toks = tokens(query)
    out = []
    for p in rows:
        tl = (p.para_text or "").lower()
        cov = sum(1 for t in toks if t in tl) / len(toks) if toks else 0
        if cov >= 0.25 or (query.strip().lower() in tl and query.strip()):
            out.append(LegalHit(
                key=f"paragraph:{p.id}", kind="paragraph",
                text=(p.para_text or "")[:800], title=f"Para {p.para_number or '(unnumbered)'}",
                meta={"id": p.id, "judgment_id": judgment_id,
                      "para_number": p.para_number, "source_page": p.source_page,
                      "extraction_method": p.extraction_method,
                      "extraction_confidence": p.extraction_confidence,
                      "court": parent.court if parent else None,
                      "judgment_date": parent.judgment_date if parent else None,
                      "neutral_citation": parent.neutral_citation if parent else None,
                      "reported_citation": parent.reported_citation if parent else None,
                      "is_fixture": parent.is_fixture if parent else None,
                      "quote": (p.para_text or "")[:500]},
                methods=["paragraph"], matched_on=[f"paragraph keyword overlap ({cov:.2f})"],
                score=round(cov, 4)))
    out.sort(key=lambda h: h.score, reverse=True)
    return out[:limit]


def search_propositions(db, query: str, limit: int = 5) -> list[LegalHit]:
    from app.db.models import LegalProposition
    toks = tokens(query)
    if not toks:
        return []
    rows = db.query(LegalProposition).all()[:200]
    out = []
    for p in rows:
        tl = (p.statement or "").lower()
        cov = sum(1 for t in toks if t in tl) / len(toks)
        if cov >= 0.3:
            out.append(LegalHit(
                key=f"proposition:{p.id}", kind="proposition",
                text=p.statement[:600], title="Legal proposition",
                meta={"id": p.id, "judgment_id": p.judgment_id,
                      "paragraph_id": p.paragraph_id, "origin": p.origin,
                      "verification_status": p.verification_status,
                      "quote": (p.quote_text or "")[:500],
                      "is_fixture": p.is_fixture},
                methods=["proposition"], matched_on=["proposition keyword match"],
                score=round(cov, 4)))
    out.sort(key=lambda h: h.score, reverse=True)
    return out[:limit]


def fuse_and_rank(lists: list[list[LegalHit]], limit: int = 20) -> list[LegalHit]:
    agg: dict[str, LegalHit] = {}
    for lst in lists:
        for rank, h in enumerate(lst, start=1):
            cur = agg.get(h.key)
            if cur is None:
                h.rrf = 1.0 / (60 + rank)
                agg[h.key] = h
            else:
                for m in h.methods:
                    if m not in cur.methods:
                        cur.methods.append(m)
                cur.matched_on.extend(m for m in h.matched_on if m not in cur.matched_on)
                cur.rrf += 1.0 / (60 + rank)
    cands = list(agg.values())
    for h in cands:
        h.score = round(h.rrf + _authority_bonus(h), 6)
    cands.sort(key=lambda h: h.score, reverse=True)
    return cands[:limit]
