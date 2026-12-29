# Document Processing & Storage (Phase 2)

## Pipeline

`Upload → Validate → Store Original → Create Record → Queue Celery Task → Extract/OCR → Persist Pages → Update Status`

The upload endpoint returns promptly with a document ID and `QUEUED` status. All heavy work
runs in the Celery worker (`process_document` task, concurrency 2, max 3 retries with backoff).

## Extraction (`apps/api/app/processing.py`)

| Format | Strategy |
|---|---|
| PDF text pages | PyMuPDF embedded-text extraction (no OCR) |
| PDF scanned/sparse pages | Rendered at 200 DPI → OCR provider; pages below `MIN_TEXT_CHARS_PER_PAGE` chars are treated as scanned |
| Mixed PDFs | Per-page decision — text pages never pay OCR cost |
| DOCX | python-docx paragraphs, chunked ~40/page into **logical pages** (never fabricated physical numbers) |
| TXT | Encoding sniffing utf-8-sig → utf-16 → latin-1, chunked ~60 lines/page |
| Images | OCR on the original; original retained |

Page numbering starts at 1. Empty/unreadable pages are recorded (`EMPTY`/`FAILED`), never
silently dropped. Whole-document failures (corrupt PDF, undecodable file) mark the document
`FAILED` and re-raise so Celery accounts the retry — a failed document is never `COMPLETED`.

## OCR providers (`OCR_PROVIDER`)

`tesseract` (default in Docker; engine installed in the API image) · `easyocr` (optional,
not installed — honestly reports unavailability) · `stub` (no engine; scanned content
records `FAILED` with "OCR unavailable", never fake text). A stub is never presented as
successful OCR. Swap providers without touching pipeline code via `get_ocr_provider()`.

## Storage (`apps/api/app/storage.py`, `STORAGE_BACKEND`)

`s3` — boto3 against PGSTY Silo locally (the `silo` service, pinned image
`pgsty/silo:RELEASE.2026-12-26T00-00-00Z`, persistent `miniodata` volume) or AWS in
production. Silo is a community-maintained MinIO fork: same S3 wire API, same
`MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD` credential names, same `/minio/*` routes and
on-disk format, so the storage interface needed no changes. The API/worker reach Silo at
`http://silo:9000`; readiness is gated by the exec-form healthcheck
`silo healthcheck ready` plus `depends_on: service_healthy`, and first use auto-creates
the bucket (idempotent `head_bucket` → `create_bucket`, race-safe for concurrent API/worker
startup). If the S3 service is unreachable, operations fail loudly — the backend never
silently falls back to `local` when `s3` is configured. `local` — filesystem fallback for
dev/tests only, selected explicitly via `STORAGE_BACKEND`. Keys are
`{org_id}/{case_id}/{uuid}{ext}`: collision-resistant, unguessable, never exposed publicly.
Previews/downloads stream through backend endpoints after `require_case_access` checks —
no public URLs, `Cache-Control: private, no-store`.

Integrity: SHA-256 checksums; re-uploading identical bytes to the same case returns the
existing record (`duplicate: true`) instead of overwriting. Upload validation uses file
signatures (magic bytes), not extensions: PDF/JPEG/PNG/TIFF sniffed, DOCX = ZIP container,
TXT = decodable text. Limits: `MAX_UPLOAD_MB` (25), `MAX_PAGES` (2000).

## Models & migration

`documents` (per-case, org-scoped, `storage_key` unique, soft-delete via parent case
cascade) · `document_pages` (unique `(document_id, page_number)`, idempotent reprocessing
replaces pages atomically) · `processing_jobs` (per-attempt history: QUEUED/RUNNING/
COMPLETED/PARTIALLY_COMPLETED/FAILED). Migration `0003_phase2_documents.py`.

## Security

Magic-byte MIME validation, extension allowlist, size caps, sanitized filenames
(`safe_filename`), path-traversal-safe storage keys, CSRF on mutations, upload rate
limits (in-memory, per IP+path), case-level + org-level isolation on every endpoint
(cross-tenant access returns 404), no document bytes in logs or audit details
(audit captures IDs/sizes/actions only). Uploads are treated as untrusted data: no
macros/scripts executed, content never reaches LLM prompts (no AI in this phase).
Known scaling note: preview/download loads the file into memory (fine ≤ 25 MB);
stream from object storage when limits rise.
