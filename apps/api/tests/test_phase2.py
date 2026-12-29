import io

import pymupdf
from docx import Document as DocxDocument
from PIL import Image, ImageDraw

from app import processing
from app.db.models import AuditLog, Document, DocumentPage, ProcessingJob
from app.storage import reset_storage
from app.tasks import process_document
from tests.conftest import TestSession, make_org_case, register


class FakeOCR:
    name = "ocr_fake"
    def ocr_image(self, png_bytes):
        assert len(png_bytes) > 100
        return ("FAKE OCR TEXT for scanned content", 0.92)


class ExplodingOCR:
    """Fails the test if OCR is invoked - proves text PDFs skip OCR."""
    name = "ocr_exploding"
    def ocr_image(self, png_bytes):
        raise AssertionError("OCR must not run for text-based PDF pages")


def _text_pdf(pages):
    doc = pymupdf.open()
    for t in pages:
        page = doc.new_page()
        page.insert_text((72, 72), (t + " ") * 30)
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def _mixed_pdf():
    doc = pymupdf.open()
    p1 = doc.new_page(); p1.insert_text((72, 72), ("Text-based first page content. ") * 30)
    doc.new_page()  # blank scanned-style page
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def _blank_pdf():
    doc = pymupdf.open(); doc.new_page()
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def _docx(paras=45):
    d = DocxDocument()
    for i in range(paras): d.add_paragraph(f"Paragraph {i + 1} of the plaint with substantive legal content.")
    buf = io.BytesIO(); d.save(buf); return buf.getvalue()


def _png():
    img = Image.new("RGB", (400, 200), "white")
    draw = ImageDraw.Draw(img); draw.rectangle([20, 20, 380, 180], outline="black", width=3)
    draw.text((40, 80), "Scanned exhibit A", fill="black")
    buf = io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()


def _upload(client, headers, case_id, filename, data, ctype):
    return client.post(f"/api/v1/cases/{case_id}/documents", files={"file": (filename, data, ctype)}, headers=headers)


def _process(doc_id):
    db = TestSession()
    try:
        return process_document(doc_id, db=db)
    finally:
        db.close()


def _setup(client):
    _, h = register(client)
    _org, case = make_org_case(client, h)
    return h, case


def _db():
    return TestSession()


# --- happy paths ---

def test_upload_txt_and_process(client):
    h, case = _setup(client)
    body = (f"Line {i} with meaningful case content.\n" for i in range(61))
    r = _upload(client, h, case["id"], "notes.txt", "".join(body).encode(), "text/plain")
    assert r.status_code == 201, r.text
    doc = r.json()["document"]
    assert doc["processing_status"] == "QUEUED" and doc["file_size"] > 0 and doc["sha256_checksum"]
    out = _process(doc["id"])
    assert out == {"status": "COMPLETED", "pages": 2, "failed": 0}
    r = client.get(f"/api/v1/documents/{doc['id']}/pages")
    pages = r.json()["pages"]
    assert [p["page_number"] for p in pages] == [1, 2]
    assert all(p["extraction_method"] == "txt" and p["processing_status"] == "COMPLETED" for p in pages)
    db = _db(); logs = [a.action for a in db.query(AuditLog).filter_by(case_id=case["id"]).all()]; db.close()
    assert "document.uploaded" in logs and "document.processing.completed" in logs


def test_text_pdf_skips_ocr(client, monkeypatch):
    monkeypatch.setattr(processing, "get_ocr_provider", lambda: ExplodingOCR())
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "plaint.pdf", _text_pdf(["Plaint averment one.", "Plaint averment two."]), "application/pdf")
    assert r.status_code == 201, r.text
    out = _process(r.json()["document"]["id"])
    assert out["status"] == "COMPLETED" and out["pages"] == 2
    pages = client.get(f"/api/v1/documents/{r.json()['document']['id']}/pages").json()["pages"]
    assert all(p["extraction_method"] == "pdf_text" for p in pages)
    assert "Plaint averment one" in pages[0]["extracted_text"]


def test_mixed_pdf_page_level_decisions(client, monkeypatch):
    monkeypatch.setattr(processing, "get_ocr_provider", lambda: FakeOCR())
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "mixed.pdf", _mixed_pdf(), "application/pdf")
    assert r.status_code == 201, r.text
    out = _process(r.json()["document"]["id"])
    assert out == {"status": "COMPLETED", "pages": 2, "failed": 0}
    pages = client.get(f"/api/v1/documents/{r.json()['document']['id']}/pages").json()["pages"]
    assert pages[0]["extraction_method"] == "pdf_text"
    assert pages[1]["extraction_method"] == "ocr_fake" and "FAKE OCR TEXT" in pages[1]["extracted_text"]


def test_image_ocr_with_confidence(client, monkeypatch):
    monkeypatch.setattr(processing, "get_ocr_provider", lambda: FakeOCR())
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "exhibit.png", _png(), "image/png")
    assert r.status_code == 201, r.text
    out = _process(r.json()["document"]["id"])
    assert out["status"] == "COMPLETED"
    pages = client.get(f"/api/v1/documents/{r.json()['document']['id']}/pages").json()["pages"]
    assert len(pages) == 1 and pages[0]["ocr_confidence"] == 0.92


def test_docx_logical_pages(client):
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "pleading.docx", _docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert r.status_code == 201, r.text
    out = _process(r.json()["document"]["id"])
    assert out["status"] == "COMPLETED" and out["pages"] == 2
    pages = client.get(f"/api/v1/documents/{r.json()['document']['id']}/pages").json()["pages"]
    assert all(p["extraction_method"] == "docx" for p in pages) and "Paragraph 1" in pages[0]["extracted_text"]


def test_ocr_unavailable_fails_honestly(client):
    """Default stub provider: a scanned-only file must FAIL, never COMPLETED."""
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "scan.pdf", _blank_pdf(), "application/pdf")
    assert r.status_code == 201, r.text
    doc_id = r.json()["document"]["id"]
    out = _process(doc_id)
    assert out["status"] == "FAILED"
    status = client.get(f"/api/v1/documents/{doc_id}/status").json()
    assert status["processing_status"] == "FAILED" and "OCR" in status["processing_error"]
    pages = client.get(f"/api/v1/documents/{doc_id}/pages").json()["pages"]
    assert pages[0]["processing_status"] == "FAILED" and pages[0]["error_message"]


def test_corrupt_pdf_failed_never_completed(client):
    import pytest
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "broken.pdf", b"%PDF-1.4 not really a pdf \x00\x01", "application/pdf")
    assert r.status_code == 201, r.text
    doc_id = r.json()["document"]["id"]
    with pytest.raises(ValueError, match="Corrupted or unreadable PDF"):
        _process(doc_id)  # whole-document failure re-raises for celery retry accounting
    status = client.get(f"/api/v1/documents/{doc_id}/status").json()
    assert status["processing_status"] == "FAILED"  # and never COMPLETED


# --- validation & security ---

def test_invalid_extension_rejected(client):
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "evil.exe", b"MZ fake", "application/octet-stream")
    assert r.status_code == 422


def test_mime_mismatch_rejected(client):
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "fake.pdf", _png(), "application/pdf")
    assert r.status_code == 422


def test_empty_file_rejected(client):
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "empty.txt", b"", "text/plain")
    assert r.status_code == 422


def test_oversize_rejected(client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "big.txt", b"hello", "text/plain")
    assert r.status_code == 413


def test_duplicate_upload_returns_existing(client):
    h, case = _setup(client)
    data = b"duplicate content " * 100
    r1 = _upload(client, h, case["id"], "a.txt", data, "text/plain")
    r2 = _upload(client, h, case["id"], "b.txt", data, "text/plain")
    assert r1.status_code == 201 and r2.status_code == 201
    assert r2.json()["document"]["duplicate"] is True
    assert r1.json()["document"]["id"] == r2.json()["document"]["id"]
    db = _db(); n = db.query(Document).filter_by(case_id=case["id"]).count(); db.close()
    assert n == 1


# --- jobs, retry, idempotency ---

def test_retry_failed_job(client):
    import pytest
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "broken.pdf", b"%PDF-1.4 garbage", "application/pdf")
    doc_id = r.json()["document"]["id"]
    with pytest.raises(ValueError):
        _process(doc_id)
    r = client.post(f"/api/v1/documents/{doc_id}/retry", headers=h)
    assert r.status_code == 200 and r.json()["document"]["processing_status"] == "QUEUED"
    db = _db(); jobs = db.query(ProcessingJob).filter_by(document_id=doc_id).count(); db.close()
    assert jobs == 3  # upload QUEUED + processing RUNNING + retry QUEUED


def test_processing_is_idempotent(client):
    h, case = _setup(client)
    r = _upload(client, h, case["id"], "notes.txt", b"hello world " * 50, "text/plain")
    doc_id = r.json()["document"]["id"]
    _process(doc_id); _process(doc_id)
    db = _db(); n = db.query(DocumentPage).filter_by(document_id=doc_id).count(); db.close()
    assert n == 1


def test_storage_persists_across_clients(client):
    h, case = _setup(client)
    data = b"persistent bytes " * 100
    r = _upload(client, h, case["id"], "keep.txt", data, "text/plain")
    key_doc = r.json()["document"]["id"]
    reset_storage()  # simulate a fresh process / restart
    dl = client.get(f"/api/v1/documents/{key_doc}/download")
    assert dl.status_code == 200 and dl.content == data


# --- authorization ---

def test_cross_user_and_cross_org_isolation(client):
    h1, case = _setup(client)
    r = _upload(client, h1, case["id"], "secret.txt", b"privileged " * 20, "text/plain")
    doc_id = r.json()["document"]["id"]
    client.cookies.clear()
    # second user, second org
    from tests.conftest import make_org_case as _mk
    from tests.conftest import register as _reg
    _, h2 = _reg(client, "b@example.com")
    _org2, _case2 = _mk(client, h2)
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/pages").status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/preview").status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/download").status_code == 404
    assert client.get(f"/api/v1/cases/{case['id']}/documents").status_code == 404
    assert client.post(f"/api/v1/cases/{case['id']}/documents", files={"file": ("x.txt", b"hi", "text/plain")}, headers=h2).status_code == 404


def test_viewer_cannot_upload_but_can_read(client):
    from app.db.models import OrganizationMember, User
    from tests.conftest import make_org_case as _mk
    from tests.conftest import register as _reg
    _, h_owner = _reg(client, "owner@example.com", name="Owner")
    org, case = _mk(client, h_owner)
    client.cookies.clear()
    _, h_viewer = _reg(client, "viewer@example.com", name="Viewer Two")
    db = _db()
    viewer = db.query(User).filter_by(email="viewer@example.com").first()
    db.add(OrganizationMember(organization_id=org["id"], user_id=viewer.id, role="viewer"))
    db.commit(); db.close()
    r = _upload(client, h_viewer, case["id"], "v.txt", b"viewer content " * 20, "text/plain")
    assert r.status_code == 403
    assert client.get(f"/api/v1/cases/{case['id']}/documents").status_code == 200


def test_preview_download_and_delete(client):
    h, case = _setup(client)
    data = b"download me " * 50
    r = _upload(client, h, case["id"], "d.txt", data, "text/plain")
    doc_id = r.json()["document"]["id"]
    p = client.get(f"/api/v1/documents/{doc_id}/preview")
    assert p.status_code == 200 and p.content == data and "inline" in p.headers["content-disposition"]
    assert p.headers["cache-control"] == "private, no-store"
    d = client.get(f"/api/v1/documents/{doc_id}/download")
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"]
    r = client.delete(f"/api/v1/documents/{doc_id}", headers=h)
    assert r.status_code == 200
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    db = _db(); logs = [a.action for a in db.query(AuditLog).filter_by(case_id=case["id"]).all()]; db.close()
    assert "document.downloaded" in logs and "document.deleted" in logs


def test_list_pagination_and_filters(client):
    h, case = _setup(client)
    for i in range(3):
        _upload(client, h, case["id"], f"file{i}.txt", f"content {i} ".encode() * 30, "text/plain")
    r = client.get(f"/api/v1/cases/{case['id']}/documents?per_page=2")
    assert r.json()["total"] == 3 and len(r.json()["documents"]) == 2
    r = client.get(f"/api/v1/cases/{case['id']}/documents?q=file1")
    assert r.json()["total"] == 1
    r = client.get(f"/api/v1/cases/{case['id']}/documents?status=QUEUED")
    assert r.json()["total"] == 3
