"""Provenance-preserving chunking over Phase 2 page text.

One chunk never crosses a document boundary; page_number/page_ref_id/char offsets
are snapshots so later reprocessing cannot silently rewrite retrieval provenance.
"""
from dataclasses import dataclass


@dataclass
class ChunkDraft:
    page_number: int
    page_ref_id: str
    chunk_index: int  # per-document, assigned by caller
    char_start: int
    char_end: int
    heading: str
    chunk_text: str
    extraction_method: str


def _paragraphs(text: str) -> list[tuple[int, int, str]]:
    """Split into (start, end, para) on blank lines, keeping char offsets."""
    paras: list[tuple[int, int, str]] = []
    start = 0
    n = len(text)
    while start < n:
        while start < n and text[start] in " \t\r\n":
            start += 1
        if start >= n:
            break
        end = text.find("\n\n", start)
        if end == -1:
            end = n
        else:
            end += 0  # end at the blank line; strip below
        para = text[start:end].strip()
        if para:
            paras.append((start, start + len(text[start:end].rstrip()), para))
        start = end + 2
    return paras


def _is_heading(para: str) -> bool:
    p = para.strip()
    return bool(p) and len(p) <= 120 and "\n" not in p and not p.endswith((".", ":", ";")) and len(p.split()) <= 12


def chunk_page_text(text: str, max_chars: int, overlap: int) -> list[dict]:
    """Split one page into paragraph-aware chunks. Returns dicts with char offsets + heading."""
    text = text or ""
    if not text.strip():
        return []
    if len(text) <= max_chars:
        paras = _paragraphs(text)
        heading = paras[0][2] if paras and _is_heading(paras[0][2]) else ""
        return [{"char_start": 0, "char_end": len(text), "heading": heading, "chunk_text": text.strip()}]
    paras = _paragraphs(text) or [(0, len(text), text)]
    chunks: list[dict] = []
    cur: list[tuple[int, int, str]] = []
    cur_len = 0

    def flush():
        if not cur:
            return
        s = cur[0][0]
        e = cur[-1][1]
        body = text[s:e].strip()
        head = cur[0][2] if _is_heading(cur[0][2]) else ""
        if not head:
            for _, _, p in cur[1:]:
                if _is_heading(p):
                    head = p
                    break
        chunks.append({"char_start": s, "char_end": e, "heading": head, "chunk_text": body})

    for p in paras:
        plen = len(p[2])
        if cur and cur_len + plen > max_chars:
            flush()
            # overlap: carry trailing paragraphs while budget allows
            carried: list[tuple[int, int, str]] = []
            carried_len = 0
            for q in reversed(cur):
                if carried_len + len(q[2]) > overlap:
                    break
                carried.insert(0, q)
                carried_len += len(q[2])
            cur = carried
            cur_len = carried_len
        cur.append(p)
        cur_len += plen
    flush()
    return [c for c in chunks if c["chunk_text"]]


def chunk_document(pages: list, max_chars: int, overlap: int) -> list[ChunkDraft]:
    """pages: objects with page_number, id, extracted_text, extraction_method, processing_status."""
    drafts: list[ChunkDraft] = []
    idx = 0
    for pg in pages:
        if (pg.processing_status or "") not in ("COMPLETED",):
            continue
        body = (pg.extracted_text or "")
        if not body.strip():
            continue
        for c in chunk_page_text(body, max_chars, overlap):
            drafts.append(ChunkDraft(page_number=pg.page_number, page_ref_id=pg.id, chunk_index=idx,
                                     char_start=c["char_start"], char_end=c["char_end"],
                                     heading=c["heading"], chunk_text=c["chunk_text"],
                                     extraction_method=pg.extraction_method or ""))
            idx += 1
    return drafts
