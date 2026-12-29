"""Phase 10 DOCX renderer on python-docx (already a platform dependency).

Editable output: styled headings with manual numbering, real tables, header /
footer with page-number fields, clickable source hyperlinks, and a TOC field
the lawyer updates on open. Content parity with the PDF comes from blocks.
"""
from __future__ import annotations


def _hyperlink(paragraph, url: str, text: str):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1D4ED8")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    rpr.append(color)
    rpr.append(underline)
    run.append(rpr)
    text_el = OxmlElement("w:t")
    text_el.text = text
    run.append(text_el)
    link.append(run)
    paragraph._p.append(link)


def _field_run(paragraph, instruction: str, display: str = ""):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    run = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    run._r.append(instr)
    run = paragraph.add_run(display)
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    run._r.append(separate)
    run = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(end)


def render_docx(blocks: list[dict], meta: dict) -> bytes:
    import io
    from docx import Document as DocxDocument
    from docx.shared import Pt, RGBColor

    doc = DocxDocument()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    for style_name, size in (("Heading 1", 15), ("Heading 2", 12)):
        hs = doc.styles[style_name]
        hs.font.name = "Calibri"
        hs.font.size = Pt(size)
        hs.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
        hs.font.bold = True

    section = doc.sections[0]
    section.header.paragraphs[0].text = str(meta.get("footer_right", ""))
    footer = section.footer.paragraphs[0]
    footer.text = f"{meta.get('footer_left', '')} · Page "
    _field_run(footer, "PAGE", "1")

    # Cover.
    doc.add_paragraph("NYAYASAHAYAK 2.0").runs[0].font.size = Pt(10)
    title = doc.add_paragraph()
    title_run = title.add_run(str(meta.get("title", "Case preparation report")))
    title_run.font.size = Pt(24)
    title_run.bold = True
    if meta.get("subtitle"):
        doc.add_paragraph(str(meta["subtitle"]))
    for label, value in meta.get("cover_rows", []):
        para = doc.add_paragraph()
        lab = para.add_run(f"{label}: ")
        lab.bold = True
        para.add_run(str(value))
    if meta.get("disclaimer"):
        para = doc.add_paragraph()
        lab = para.add_run("Limitations and disclaimer. ")
        lab.bold = True
        para.add_run(str(meta["disclaimer"]))
    doc.add_page_break()

    # TOC field (Word fills it on open after Update Field).
    toc_para = doc.add_paragraph()
    toc_para.add_run("Contents (right-click → Update Field after opening in Word)").italic = True
    _field_run(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u', "")
    doc.add_paragraph("Update the table above after opening: right-click → Update Field → Update entire table.")
    doc.add_page_break()

    n = 0
    for bl in blocks:
        k = bl.get("kind")
        if k == "h1":
            n += 1
            doc.add_heading(f"{n}. {bl.get('text', '')}", level=1)
        elif k == "h2":
            doc.add_heading(bl.get("text", ""), level=2)
        elif k == "p":
            text = bl.get("text", "")
            para = doc.add_paragraph()
            url = _extract_url(text)
            if url:
                before, _, after = text.partition(url)
                para.add_run(before)
                _hyperlink(para, url, url)
                para.add_run(after)
            else:
                para.add_run(text)
        elif k == "bullets":
            for it in bl.get("items", []):
                doc.add_paragraph(str(it), style="List Bullet")
        elif k == "record":
            for label, value in bl.get("rows", []):
                para = doc.add_paragraph()
                lab = para.add_run(f"{label}: ")
                lab.bold = True
                para.add_run(str(value))
            doc.add_paragraph("")
        elif k == "warning":
            para = doc.add_paragraph()
            lab = para.add_run("Note: ")
            lab.bold = True
            lab.italic = True
            note = para.add_run(bl.get("text", ""))
            note.italic = True
        elif k == "table":
            headers = list(bl.get("headers", []))
            rows = [list(r) for r in bl.get("rows", [])]
            table = doc.add_table(rows=1 + len(rows), cols=max(1, len(headers)))
            table.style = "Table Grid"
            for i, header in enumerate(headers):
                cell = table.cell(0, i)
                cell.text = ""
                run = cell.paragraphs[0].add_run(str(header))
                run.bold = True
            for ri, row in enumerate(rows, start=1):
                for i in range(len(headers)):
                    cell = table.cell(ri, i)
                    cell.text = ""
                    val = str(row[i]) if i < len(row) and row[i] else "—"
                    cell.paragraphs[0].add_run(val)
            doc.add_paragraph("")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _extract_url(text: str) -> str:
    for token in text.split():
        clean = token.strip("“”\"'(),.")
        if clean.startswith("http://") or clean.startswith("https://"):
            return clean
    return ""
