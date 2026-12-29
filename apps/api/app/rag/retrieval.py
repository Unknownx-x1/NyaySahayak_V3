"""Hybrid retrieval: vector (pg) + FTS (pg) + keyword (all dialects) + structured
Phase 3 intelligence. Every query is scoped by (organization_id, case_id) at the SQL
level — candidate filtering never happens in Python over another tenant's rows.

Fusion: Reciprocal Rank Fusion, score = sum(1/(k+rank)), k configurable (default 60).
Rerank: deterministic local scorer (semantic rank + lexical coverage + exact-literal
matches + tiny review bonus). Scores are retrieval diagnostics, never legal confidence.
"""
import re
from dataclasses import dataclass, field

from sqlalchemy import func, or_

STOPWORDS = frozenset("""
a an and are as at be but by can did do does for from had has have her his how i if in into is it its
of on or our said say says shall should so such than that the their them then there these they this to
was were what when where which who will with within would your you we he she they them case document
page paragraph above below following per under between also any each other more most such than too very
about tell tells exact quote quotes verbatim me my us
""".split())


def tokenize(q: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+(?:[./-][a-z0-9]+)*", (q or "").lower())
    return [t for t in toks if t not in STOPWORDS and len(t) > 1][:12]


@dataclass
class Candidate:
    key: str
    source: str  # chunk | intel
    text: str
    document_id: str
    document_name: str
    page_number: int | None
    quote: str
    chunk_id: str = ""
    intel_kind: str = ""
    intel_id: str = ""
    epistemic: str = ""
    review_status: str = ""
    methods: list[str] = field(default_factory=list)
    ranks: dict = field(default_factory=dict)
    rrf: float = 0.0
    score: float = 0.0


def is_pg(db) -> bool:
    try:
        return db.bind.dialect.name == "postgresql"
    except Exception:
        return False


def doc_name_map(db, case_id: str) -> dict[str, str]:
    from app.db.models import Document
    return {d.id: d.original_filename for d in db.query(Document).filter_by(case_id=case_id).all()}


def retrieve_keyword(db, case, qinfo: dict, names: dict, limit: int = 30) -> list[tuple]:
    """Dialect-portable lexical retrieval. Returns [(chunk, score)]."""
    from app.db.models import DocumentChunk
    terms = tokenize(qinfo["question"])
    phrases = [p.lower() for p in qinfo.get("phrases", [])]
    literals = [s.lower() for s in qinfo.get("amounts", []) + qinfo.get("provisions", []) + qinfo.get("dates", [])]
    if not terms and not phrases:
        return []
    conds = [DocumentChunk.chunk_text.ilike(f"%{t}%") for t in terms[:8]]
    conds += [DocumentChunk.chunk_text.ilike(f"%{p}%") for p in phrases[:3]]
    # a question naming a document must reach that document's chunks even when the
    # words appear only in the filename (e.g. "summarize the written statement")
    for did, dname in (names or {}).items():
        fn = (dname or "").lower()
        stem = fn.rsplit(".", 1)[0] if "." in fn else fn
        if fn and any((t in fn) or (stem and stem in t) for t in terms):
            conds.append(DocumentChunk.document_id == did)
    rows = (db.query(DocumentChunk)
            .filter_by(organization_id=case.organization_id, case_id=case.id)
            .filter(or_(*conds)).limit(300).all())
    out = []
    for c in rows:
        tl = (c.chunk_text or "").lower()
        hits = sum(1 for t in terms if t in tl)
        cov = (hits / len(terms)) if terms else 0
        bonus = min(1.0, 0.5 * sum(1 for p in phrases if p and p in tl))
        bonus += 0.5 if any(s and s in tl for s in literals) else 0
        fname = (names.get(c.document_id, "") or "").lower()
        stem = fname.rsplit(".", 1)[0] if "." in fname else fname
        if fname and any((t in fname) or (stem and stem in t) for t in terms):
            bonus += 0.5  # question names the document itself
        score = cov + min(bonus, 1.0)
        if score > 0:
            out.append((c, score, names.get(c.document_id, "")))
    out.sort(key=lambda t: t[1], reverse=True)
    return out[:limit]


def retrieve_fts(db, case, qinfo: dict, names: dict, limit: int = 30) -> list[tuple]:
    """PostgreSQL full-text search over chunk tsv. Returns [(chunk, score)]."""
    from app.db.models import DocumentChunk
    if not is_pg(db):
        return []
    clean = re.sub(r"[^\w\s]", " ", qinfo["question"])[:500]
    if not clean.strip():
        return []
    q = func.plainto_tsquery("english", clean)
    rank = func.ts_rank(DocumentChunk.tsv, q)
    rows = (db.query(DocumentChunk, rank.label("r"))
            .filter_by(organization_id=case.organization_id, case_id=case.id)
            .filter(DocumentChunk.tsv.op("@@")(q))
            .order_by(rank.desc()).limit(limit).all())
    top = max([r for _, r in rows] or [1.0])
    return [(c, (r / top if top else 0), names.get(c.document_id, "")) for c, r in rows]


def retrieve_vector(db, case, vec: list[float] | None, model_id: str, dim: int,
                    names: dict, limit: int = 30) -> list[tuple]:
    """pgvector cosine search, prefiltered by model+dim. Returns [(chunk, score)]."""
    from app.db.models import ChunkEmbedding, DocumentChunk
    if not vec or not is_pg(db):
        return []
    dist = ChunkEmbedding.embedding.cosine_distance(vec)
    rows = (db.query(DocumentChunk, dist.label("d"))
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .filter(DocumentChunk.organization_id == case.organization_id,
                    DocumentChunk.case_id == case.id,
                    ChunkEmbedding.model == model_id, ChunkEmbedding.dim == dim)
            .order_by(dist).limit(limit).all())
    return [(c, 1.0 / (1.0 + float(d)), names.get(c.document_id, "")) for c, d in rows]


CATEGORY_KINDS = {
    "FACT_LOOKUP": ["facts"], "PARTY_LOOKUP": ["entities"], "CLAIM_LOOKUP": ["claims"],
    "EVENT_LOOKUP": ["events"], "EVIDENCE_LOOKUP": ["evidence"],
    "LEGAL_REFERENCE_LOOKUP": ["legal-references"],
    # money questions need both normalized records AND the underlying factual statements
    # (facts carry epistemic labels and attributions that financial rows lack)
    "FINANCIAL_LOOKUP": ["financials", "facts"],
    "CONTRADICTION_LOOKUP": ["contradictions", "facts"],
    "DOCUMENT_SUMMARY": [], "CROSS_DOCUMENT_COMPARISON": ["contradictions", "claims"],
    "GENERAL_CASE_QUESTION": ["facts", "claims", "events", "entities"],
}


def retrieve_structured(db, case, qinfo: dict, names: dict, limit: int = 20) -> list[Candidate]:
    """Search Phase 3 latest-run items. Review status is surfaced, never a filter:
    unreviewed extraction stays visible with its PENDING_REVIEW label."""
    from app.api.v1.intelligence import KIND_SEARCH_COLS, KINDS, _latest_run_ids
    run_ids = _latest_run_ids(db, case.id)
    if not run_ids:
        return []
    terms = tokenize(qinfo["question"]) + [p.lower() for p in qinfo.get("phrases", [])]
    lits = [s.lower() for s in qinfo.get("amounts", []) + qinfo.get("provisions", []) + qinfo.get("dates", [])]
    out: list[Candidate] = []
    for kind in CATEGORY_KINDS.get(qinfo["category"], ["facts"]):
        model = KINDS.get(kind)
        if model is None:
            continue
        cols = KIND_SEARCH_COLS[kind]
        conds = []
        for t in terms[:8]:
            conds.append(or_(*[getattr(model, c).ilike(f"%{t}%") for c in cols]))
        if not conds:
            continue
        rows = (db.query(model).filter(model.case_id == case.id, model.extraction_run_id.in_(run_ids))
                .filter(or_(*conds)).limit(60).all())
        for r in rows:
            hay = " ".join(str(getattr(r, c) or "") for c in cols).lower()
            hits = sum(1 for t in terms if t in hay)
            cov = hits / len(terms) if terms else 0
            bonus = 0.5 if any(s and s in hay for s in lits) else 0
            # structured relevance floor mirrors the lexical one: a weak overlap with an
            # extracted item must not ground an answer on its own
            if cov + bonus < 0.5:
                continue
            main = str(getattr(r, cols[0]) or "")[:600]
            second = str(getattr(r, cols[1]) or "")[:600] if len(cols) > 1 else ""
            text = (main + ("\n" + second if second else "")).strip() or "(record with no display text)"
            out.append(Candidate(
                key=f"intel:{kind}:{r.id}", source="intel", text=text,
                document_id=r.document_id, document_name=names.get(r.document_id, ""),
                page_number=r.page_number, quote=r.quote_text or "",
                intel_kind=kind, intel_id=r.id,
                epistemic=getattr(r, "epistemic", "") or "",
                review_status=r.review_status or ""))
            out[-1].score = cov + bonus
    out.sort(key=lambda c: c.score, reverse=True)
    return out[:limit]


def fuse(named_lists: list[tuple[str, list]], k: int = 60) -> list[Candidate]:
    """RRF over [(method_name, ranked_list)]. Chunk entries are (row, score, doc_name)
    tuples; intel entries are already Candidates."""
    agg: dict[str, Candidate] = {}
    for method, lst in named_lists:
        for rank, entry in enumerate(lst, start=1):
            if isinstance(entry, Candidate):
                c = agg.setdefault(entry.key, entry)
            else:
                row, _s, dname = entry
                key = f"chunk:{row.id}"
                c = agg.get(key)
                if c is None:
                    c = agg[key] = Candidate(
                        key=key, source="chunk", text=row.chunk_text or "",
                        document_id=row.document_id, document_name=dname,
                        page_number=row.page_number, quote=(row.chunk_text or "")[:500],
                        chunk_id=row.id)
            if method not in c.methods:
                c.methods.append(method)
            c.ranks[method] = rank
            c.rrf += 1.0 / (k + rank)
    cands = list(agg.values())
    cands.sort(key=lambda c: c.rrf, reverse=True)
    return cands


def rerank(cands: list[Candidate], qinfo: dict, top_k: int) -> list[Candidate]:
    """Deterministic local rerank. rrf_norm carries semantic/lexical rank signal;
    lexical quality adds coverage + exact-literal bonuses. `score` is a retrieval
    diagnostic recorded in the message trace — never presented as legal confidence."""
    if not cands:
        return []
    max_rrf = max(c.rrf for c in cands) or 1.0
    terms = tokenize(qinfo["question"])
    phrases = [p.lower() for p in qinfo.get("phrases", [])]
    lits = [s.lower() for s in qinfo.get("amounts", []) + qinfo.get("provisions", []) + qinfo.get("dates", [])]
    for c in cands:
        tl = (c.text or "").lower()
        cov = (sum(1 for t in terms if t in tl) / len(terms)) if terms else 0
        lex = min(1.5, cov + min(1.0, 0.5 * sum(1 for p in phrases if p and p in tl))
                  + (0.5 if any(s and s in tl for s in lits) else 0)) / 1.5
        review_bonus = 0.05 if c.review_status in ("ACCEPTED", "CORRECTED") else 0.0
        c.score = 0.55 * (c.rrf / max_rrf) + 0.45 * lex + review_bonus
    cands.sort(key=lambda c: c.score, reverse=True)
    if qinfo.get("category") == "CONTRADICTION_LOOKUP":
        # diversity: prefer candidates spanning at least two documents in the top slots
        seen: set[str] = set()
        div: list[Candidate] = []
        rest: list[Candidate] = []
        for c in cands:
            (div if c.document_id not in seen else rest).append(c)
            seen.add(c.document_id)
        cands = (div + rest)[:max(top_k * 2, top_k)]
        cands.sort(key=lambda c: (c.document_id in {d.document_id for d in div[:2]}, c.score), reverse=True)
    return cands[:top_k]


def retrieve(db, case, qinfo: dict, vec: list[float] | None, model_id: str, dim: int,
             names: dict, top_k: int, rrf_k: int = 60) -> tuple[list[Candidate], dict]:
    """Run all available methods, fuse, rerank. Returns (candidates, debug)."""
    from app.db.models import DocumentChunk as _DC
    kw = retrieve_keyword(db, case, qinfo, names)
    fts = retrieve_fts(db, case, qinfo, names)
    vv = retrieve_vector(db, case, vec, model_id, dim, names)
    st = retrieve_structured(db, case, qinfo, names)
    cands = fuse([("keyword", kw), ("fts", fts), ("vector", vv), ("structured", st)], k=rrf_k)
    if not cands and qinfo.get("category") == "DOCUMENT_SUMMARY":
        # explicit summarization with no lexical hook: deterministic fallback to the
        # opening chunks of each document (never another case's material).
        firsts = (db.query(_DC).filter_by(organization_id=case.organization_id, case_id=case.id)
                  .order_by(_DC.document_id, _DC.chunk_index).limit(top_k * 4).all())
        seen: set[str] = set()
        for row in firsts:
            if row.document_id in seen:
                continue
            seen.add(row.document_id)
            c = Candidate(key=f"chunk:{row.id}", source="chunk", text=row.chunk_text or "",
                          document_id=row.document_id, document_name=names.get(row.document_id, ""),
                          page_number=row.page_number, quote=(row.chunk_text or "")[:500],
                          chunk_id=row.id, methods=["summary-fallback"], ranks={"summary-fallback": 1},
                          rrf=1.0 / (rrf_k + 1), score=0.1)
            cands.append(c)
            if len(cands) >= top_k:
                break
    top = rerank(cands, qinfo, top_k)
    max_kw = max([s for _, s, _ in kw] or [0.0])
    debug = {"methods_used": ["keyword"] + (["fts"] if fts or is_pg(db) else [])
             + (["vector"] if vec else []) + (["structured"] if st else []),
             "counts": {"keyword": len(kw), "fts": len(fts), "vector": len(vv), "structured": len(st)},
             "max_kw_score": round(max_kw, 4)}
    return top, debug
