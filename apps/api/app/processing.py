"""Document processing: validation, extraction, OCR. Treats uploads as untrusted."""
import hashlib
import io
import os
import re
from dataclasses import dataclass

ALLOWED = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".tif": "image/tiff", ".tiff": "image/tiff"}
MIN_TEXT = 20

def sha256(data: bytes) -> str: return hashlib.sha256(data).hexdigest()

def detect_mime(data: bytes, ext: str) -> str | None:
    if data.startswith(b"%PDF-"): return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"): return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "image/png"
    if data.startswith((b"II*\x00", b"MM\x00*")): return "image/tiff"
    if data.startswith(b"PK\x03\x04") and ext == ".docx": return ALLOWED[".docx"]
    if ext == ".txt":
        try: data.decode("utf-8"); return "text/plain"
        except Exception:
            try: data.decode("latin-1"); return "text/plain"
            except Exception: return None
    return None

def safe_filename(name: str) -> str:
    base = os.path.basename(name or "upload").strip().replace("\x00", "")
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base)[:200]
    return base or "upload"

@dataclass
class PageResult:
    page_number: int
    text: str = ""
    method: str = "none"
    confidence: float | None = None
    status: str = "COMPLETED"
    error: str = ""

class OCRUnavailable(Exception): pass

try:
    from PIL import Image as _PILImage
    # Pillow only warns on deceptive images by default; refuse instead.
    _PILImage.MAX_IMAGE_PIXELS = 50_000_000
except Exception:
    pass

def get_ocr_provider():
    from app.core.config import get_settings
    name = get_settings().ocr_provider
    if name == "tesseract": return TesseractOCR()
    if name == "easyocr": return EasyOCRProvider()
    raise OCRUnavailable(f"OCR provider '{name}' is not configured with a real engine")

class TesseractOCR:
    name = "ocr_tesseract"
    def ocr_image(self, png_bytes: bytes) -> tuple[str, float | None]:
        import shutil
        if not shutil.which("tesseract"): raise OCRUnavailable("Tesseract binary not installed")
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        text = pytesseract.image_to_string(img).strip()
        conf = None
        try:
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            vals = [float(c) for c in data.get("conf", []) if float(c) >= 0]
            conf = sum(vals) / len(vals) / 100.0 if vals else None
        except Exception: pass
        return text, conf

class EasyOCRProvider:
    """Optional provider. easyocr (and torch) is NOT a required dependency;
    if it is not installed, OCR honestly fails instead of faking results."""
    name = "ocr_easyocr"
    _reader = None
    def ocr_image(self, png_bytes: bytes) -> tuple[str, float | None]:
        try:
            import easyocr
        except ImportError as e:
            raise OCRUnavailable(f"easyocr is not installed: {e}") from e
        import numpy as np
        from PIL import Image
        if EasyOCRProvider._reader is None:
            EasyOCRProvider._reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        img = np.array(Image.open(io.BytesIO(png_bytes)).convert("RGB"))
        results = EasyOCRProvider._reader.readtext(img)
        text = "\n".join(r[1] for r in results)
        conf = sum(r[2] for r in results) / len(results) if results else None
        return text.strip(), conf

def _ocr_page(png: bytes) -> PageResult:
    try:
        provider = get_ocr_provider()
        text, conf = provider.ocr_image(png)
        if text: return PageResult(0, text, provider.name, conf, "COMPLETED")
        return PageResult(0, "", provider.name, conf, "EMPTY", "OCR found no readable text")
    except OCRUnavailable as e:
        return PageResult(0, "", "none", None, "FAILED", f"OCR unavailable: {e}")
    except Exception as e:
        return PageResult(0, "", "none", None, "FAILED", f"OCR failed: {e}")

def extract_pdf(data: bytes, min_text: int = MIN_TEXT, max_pages: int = 2000) -> list[PageResult]:
    import pymupdf
    try: doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e: raise ValueError(f"Corrupted or unreadable PDF: {e}") from e
    if doc.page_count > max_pages: raise ValueError(f"PDF exceeds max pages ({max_pages})")
    out: list[PageResult] = []
    for i, page in enumerate(doc, start=1):
        text = (page.get_text("text") or "").strip()
        if len(text) >= min_text:
            out.append(PageResult(i, text, "pdf_text")); continue
        # scanned / sparse page -> OCR on rendered pixels
        try: png = page.get_pixmap(dpi=200).tobytes("png")
        except Exception as e:
            out.append(PageResult(i, text, "pdf_text" if text else "none", None, "FAILED" if not text else "COMPLETED", f"Page render failed: {e}")); continue
        r = _ocr_page(png); r.page_number = i
        if r.status == "FAILED" and text:  # keep sparse embedded text, record OCR failure
            r.text, r.method, r.status = text, "pdf_text", "COMPLETED"; r.error = f"OCR failed; kept embedded text. {r.error}"
        out.append(r)
    return out

def extract_image(data: bytes) -> list[PageResult]:
    from PIL import Image
    try: img = Image.open(io.BytesIO(data)); img.load()
    except Exception as e: raise ValueError(f"Unreadable image: {e}") from e
    buf = io.BytesIO(); img.convert("RGB").save(buf, format="PNG")
    r = _ocr_page(buf.getvalue()); r.page_number = 1
    return [r]

# A 25 MB upload cap does not stop archive bombs: a small zip can expand to
# gigabytes. Refuse to parse archives whose uncompressed total exceeds this.
MAX_ARCHIVE_EXPANDED_BYTES = 200_000_000


def _check_archive_size(data: bytes, label: str) -> None:
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(i.file_size for i in z.infolist())
    except Exception as e:
        raise ValueError(f"Unreadable {label} archive: {e}") from e
    if total > MAX_ARCHIVE_EXPANDED_BYTES:
        raise ValueError(f"{label} expands to {total} bytes, over the {MAX_ARCHIVE_EXPANDED_BYTES} safety cap")


def extract_docx(data: bytes) -> list[PageResult]:
    import docx as docx_lib
    _check_archive_size(data, "DOCX")
    try: d = docx_lib.Document(io.BytesIO(data))
    except Exception as e: raise ValueError(f"Unreadable DOCX: {e}") from e
    paras = [p.text for p in d.paragraphs]
    # Logical pages: chunk paragraphs (~40/page). Never fabricate PDF page numbers; UI labels these logical pages.
    chunks: list[str] = []
    for i in range(0, len(paras), 40): chunks.append("\n".join(paras[i:i + 40]).strip())
    if not chunks: chunks = [""]
    return [PageResult(i + 1, t, "docx", None, "COMPLETED" if t else "EMPTY", "" if t else "No readable text") for i, t in enumerate(chunks)]

def extract_txt(data: bytes) -> list[PageResult]:
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try: text = data.decode(enc); break
        except Exception: continue
    else: raise ValueError("Unable to decode text file")
    lines = text.splitlines()
    chunks = ["\n".join(lines[i:i + 60]).strip() for i in range(0, len(lines), 60)] or [""]
    return [PageResult(i + 1, t, "txt", None, "COMPLETED" if t else "EMPTY", "" if t else "Empty page") for i, t in enumerate(chunks)]

def extract(data: bytes, ext: str) -> list[PageResult]:
    from app.core.config import get_settings
    s = get_settings()
    if ext == ".pdf": return extract_pdf(data, s.min_text_chars_per_page, s.max_pages)
    if ext == ".docx": return extract_docx(data)
    if ext == ".txt": return extract_txt(data)
    return extract_image(data)
