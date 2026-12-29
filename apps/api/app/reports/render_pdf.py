"""Phase 10 PDF renderer on PyMuPDF (already a platform dependency).

Professional, print-suitable output: cover page, page-numbered table of
contents, numbered sections, wrapped tables, footers with page numbers.
No screenshots, no invented content — everything comes from blocks.
"""
from __future__ import annotations

import os

PAGE_W, PAGE_H = 595.0, 842.0  # A4
MARGIN = 56.0
CONTENT_W = PAGE_W - 2 * MARGIN
FOOTER_Y = PAGE_H - 36.0

_FONT_CANDIDATES = (
    # Small Devanagari-capable fonts first: embedding a 5MB collection into
    # every report would bloat artifacts for no reason.
    r"C:/Windows/Fonts/aparaj.ttf",
    "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    r"C:/Windows/Fonts/Nirmala.ttc",
    r"C:/Windows/Fonts/Nirmala.ttf",
)


def _unicode_fontfile() -> str | None:
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _needs_unicode(text: str) -> bool:
    return any(ord(c) > 255 for c in text)


class _Doc:
    def __init__(self):
        import fitz
        self.fitz = fitz
        self.doc = fitz.open()
        self.uni_file = _unicode_fontfile()
        self.page = None
        self.y = 0.0
        self.footer_left = ""
        self.footer_right = ""

    def new_page(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        if self.uni_file:
            try:
                self.page.insert_font(fontname="uni", fontfile=self.uni_file)
            except Exception:
                pass
        self.y = MARGIN
        return self.page

    def _fonts(self, text: str, bold: bool, serif: bool):
        if _needs_unicode(text) and self.uni_file:
            return "uni", 10.0
        if bold and serif:
            return "tibo", 13.0
        if serif:
            return "tiro", 11.0
        return ("hebo", 10.0) if bold else ("helv", 10.0)

    def _width(self, text: str, fontname: str, size: float) -> float:
        try:
            f = self.fitz.Font(fontname=fontname) if fontname != "uni" else self.fitz.Font(fontfile=self.uni_file)
            return f.text_length(text, fontsize=size)
        except Exception:
            return len(text) * size * 0.5

    def _wrap(self, text: str, fontname: str, size: float, width: float) -> list[str]:
        words, lines, cur = (text or "").split(), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if self._width(trial, fontname, size) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines or [""]

    def _ensure(self, height: float):
        if self.y + height > FOOTER_Y - 12:
            self.new_page()

    def footerize(self):
        for i, page in enumerate(self.doc):
            n = i + 1
            page.insert_text((MARGIN, FOOTER_Y), self.footer_left,
                             fontname="helv", fontsize=8)
            label = f"{self.footer_right} · Page {n} of {len(self.doc)}"
            w = self._width(label, "helv", 8)
            page.insert_text((PAGE_W - MARGIN - w, FOOTER_Y), label,
                             fontname="helv", fontsize=8)

    # -- primitives ---------------------------------------------------------
    def para(self, text: str, bold=False, serif=False, size=None, indent=0.0, gap=6.0):
        fontname, defsize = self._fonts(text, bold, serif)
        size = size or defsize
        for line in self._wrap(text, fontname, size, CONTENT_W - indent):
            self._ensure(size + 4)
            self.page.insert_text((MARGIN + indent, self.y), line,
                                  fontname=fontname, fontsize=size)
            self.y += size + 3
        self.y += gap

    def h1(self, text: str, numbered: str = ""):
        self._ensure(60)
        self.y += 6
        title = f"{numbered}  {text}" if numbered else text
        fontname = "tibo" if not (_needs_unicode(title) and self.uni_file) else "uni"
        self.page.insert_text((MARGIN, self.y), title, fontname=fontname, fontsize=13)
        self.y += 20
        self.page.draw_line((MARGIN, self.y), (PAGE_W - MARGIN, self.y), width=0.6)
        self.y += 10

    def h2(self, text: str):
        self._ensure(30)
        self.y += 4
        fontname = "hebo" if not (_needs_unicode(text) and self.uni_file) else "uni"
        self.page.insert_text((MARGIN, self.y), text, fontname=fontname, fontsize=10.5)
        self.y += 16

    def bullets(self, items: list[str]):
        for it in items:
            fontname, size = self._fonts("• " + it, False, False)
            for li, line in enumerate(self._wrap(it, fontname, size, CONTENT_W - 14)):
                self._ensure(size + 4)
                prefix = "• " if li == 0 else "  "
                self.page.insert_text((MARGIN + 14, self.y), prefix + line,
                                      fontname=fontname, fontsize=size)
                self.y += size + 2
            self.y += 3

    def warning(self, text: str):
        fontname, size = self._fonts(text, False, False)
        lines = self._wrap(text, fontname, size, CONTENT_W - 20)
        h = len(lines) * (size + 3) + 12
        self._ensure(h)
        y0 = self.y
        for line in lines:
            self.y += size + 3
            self.page.insert_text((MARGIN + 10, self.y), line,
                                  fontname=fontname, fontsize=size)
        self.y += 8
        self.page.draw_rect((MARGIN, y0, PAGE_W - MARGIN, self.y + 2), width=0.6)
        self.y += 8

    def record(self, rows: list):
        for label, value in rows:
            lab = f"{label}: "
            fontname, size = self._fonts(lab + value, False, False)
            bfont = "hebo" if not (_needs_unicode(lab) and self.uni_file) else "uni"
            wrapped = self._wrap(lab + value, fontname, size, CONTENT_W)
            for li, line in enumerate(wrapped):
                self._ensure(size + 4)
                if li == 0:
                    self.page.insert_text((MARGIN, self.y), lab, fontname=bfont, fontsize=size)
                    rest = line[len(lab):]
                    if rest:
                        lx = MARGIN + self._width(lab, bfont, size)
                        self.page.insert_text((lx, self.y), rest, fontname=fontname, fontsize=size)
                else:
                    self.page.insert_text((MARGIN + 10, self.y), line, fontname=fontname, fontsize=size)
                self.y += size + 2
            self.y += 2
        self.y += 4

    def table(self, headers: list[str], rows: list[list]):
        widths = [CONTENT_W * w for w in self._col_widths(headers, rows)]
        size = 9.0
        header_lines = [self._wrap(hd, "hebo", size, widths[i] - 6) for i, hd in enumerate(headers)]
        hh = max(len(lines) for lines in header_lines) * (size + 2) + 8
        self._ensure(hh + 20)
        y0 = self.y
        x = MARGIN
        for i, h in enumerate(headers):
            for li, line in enumerate(header_lines[i]):
                self.page.insert_text((x + 3, self.y + 4 + li * (size + 2)), line,
                                      fontname="hebo", fontsize=size)
            x += widths[i]
        self.y += hh
        self.page.draw_rect((MARGIN, y0, PAGE_W - MARGIN, self.y), width=0.6)
        for row in rows:
            cells = [self._wrap(c or "—", "helv" if not (_needs_unicode(c or "") and self.uni_file) else "uni",
                                size, widths[i] - 6) for i, c in enumerate(row)]
            rh = max(len(c) for c in cells) * (size + 2) + 6
            self._ensure(rh)
            y0 = self.y
            x = MARGIN
            for i, cell in enumerate(cells):
                fn = "helv" if not (_needs_unicode(row[i] or "") and self.uni_file) else "uni"
                for li, line in enumerate(cell):
                    self.page.insert_text((x + 3, self.y + 4 + li * (size + 2)), line,
                                          fontname=fn, fontsize=size)
                x += widths[i]
            self.y += rh
            self.page.draw_line((MARGIN, self.y), (PAGE_W - MARGIN, self.y), width=0.4)
            _ = y0
        self.y += 8

    @staticmethod
    def _col_widths(headers, rows):
        n = len(headers)
        if n == 0:
            return []
        if n <= 2:
            base = [0.28, 0.72][:n]
        elif n == 3:
            base = [0.3, 0.45, 0.25]
        elif n == 4:
            base = [0.3, 0.28, 0.17, 0.25]
        else:
            base = [0.24, 0.34, 0.2, 0.12, 0.1][:n]
            if len(base) < n:
                base += [1.0 / n] * (n - len(base))
        s = sum(base)
        return [w / s for w in base]

    # -- block driver --------------------------------------------------------
    def emit(self, blocks: list[dict], numbered: bool):
        n = 0
        for bl in blocks:
            k = bl.get("kind")
            if k == "h1":
                n += 1
                self.h1(bl.get("text", ""), f"{n}." if numbered else "")
            elif k == "h2":
                self.h2(bl.get("text", ""))
            elif k == "p":
                self.para(bl.get("text", ""))
            elif k == "bullets":
                self.bullets(list(bl.get("items", [])))
            elif k == "table":
                self.table(list(bl.get("headers", [])), [list(r) for r in bl.get("rows", [])])
            elif k == "record":
                self.record(list(bl.get("rows", [])))
            elif k == "warning":
                self.warning("Note: " + bl.get("text", ""))


def _toc_pages(entry_count: int) -> int:
    return max(1, (entry_count + 40) // 41)


def render_pdf(blocks: list[dict], meta: dict) -> tuple[bytes, int, str]:
    """Returns (pdf bytes, page count, font note). Two-pass so the TOC carries
    real pages. The font note records which unicode font was embedded, or that
    none was available (latin base fonts only)."""
    # Pass 1: body alone to learn h1 start pages.
    body = _Doc()
    body.new_page()
    body.emit(blocks, numbered=True)
    # Walk blocks again on a probe doc, recording the page index at each h1.
    starts: list[int] = []
    probe = _Doc()
    probe.new_page()
    pn = 0
    for bl in blocks:
        if bl.get("kind") == "h1":
            pn += 1
            starts.append(len(probe.doc))
        probe.emit([bl], numbered=False)
    body_pages = len(body.doc)

    entries = []
    nn = 0
    for i, bl in enumerate(blocks):
        if bl.get("kind") == "h1":
            nn += 1
            entries.append((f"{nn}. {bl.get('text','')}", starts[i] if i < len(starts) else body_pages))

    toc_n = _toc_pages(len(entries))
    offset = 1 + toc_n  # cover + TOC
    final = _Doc()
    final.footer_left = str(meta.get("footer_left", ""))
    final.footer_right = str(meta.get("footer_right", ""))
    # Cover
    final.new_page()
    y = 120.0
    for text, fontname, size, gap in [
        ("NYAYASAHAYAK 2.0", "helv", 10, 10),
        (meta.get("title", "Case preparation report"), "tibo", 22, 12),
        (meta.get("subtitle", ""), "helv", 12, 24),
    ]:
        if not text:
            continue
        fn = fontname if not (_needs_unicode(text) and final.uni_file) else "uni"
        for line in final._wrap(text, fn, size, CONTENT_W):
            final.page.insert_text((MARGIN, y), line, fontname=fn, fontsize=size)
            y += size + 5
        y += gap
    for label, value in meta.get("cover_rows", []):
        fn = "helv" if not (_needs_unicode(label + value) and final.uni_file) else "uni"
        final.page.insert_text((MARGIN, y), f"{label}: {value}", fontname=fn, fontsize=10)
        y += 18
    if meta.get("disclaimer"):
        y += 12
        for line in final._wrap(meta["disclaimer"], "helv", 8.5, CONTENT_W):
            final.page.insert_text((MARGIN, y), line, fontname="helv", fontsize=8.5)
            y += 13
    # TOC
    for _ in range(toc_n):
        final.new_page()
    tp = final.doc[1]
    ty = MARGIN
    tp.insert_text((MARGIN, ty), "Contents", fontname="tibo", fontsize=13)
    ty += 24
    per_page = 41
    for idx, (title, bpage) in enumerate(entries):
        if idx and idx % per_page == 0:
            tp = final.doc[1 + idx // per_page]
            ty = MARGIN
        pg = str(bpage + offset)
        tp.insert_text((MARGIN, ty), title[:80], fontname="helv", fontsize=9.5)
        w = final._width(pg, "helv", 9.5)
        tp.insert_text((PAGE_W - MARGIN - w, ty), pg, fontname="helv", fontsize=9.5)
        dots = max(0, int((PAGE_W - 2 * MARGIN - final._width(title[:80], "helv", 9.5) - w - 16) / 4))
        tp.insert_text((MARGIN + final._width(title[:80], "helv", 9.5) + 6, ty), "· " * min(dots, 60),
                       fontname="helv", fontsize=9.5)
        ty += 15
    # Body: copy pages from pass-1 doc
    for pno in range(body_pages):
        final.doc.new_page(width=PAGE_W, height=PAGE_H)
        final.doc[-1].show_pdf_page(final.doc[-1].rect, body.doc, pno)
    # Fix footer page numbers across all pages
    final.footerize()
    data = final.doc.tobytes()
    # Reopen to count pages reliably
    import fitz
    count = fitz.open(stream=data, filetype="pdf").page_count
    note = f"unicode:{final.uni_file}" if final.uni_file else "latin-only: no unicode font found on host"
    return data, count, note
