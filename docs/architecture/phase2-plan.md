# Phase 2 Implementation Plan (audit summary)

Audit: Phase 1 models (User/Org/Member/Session/Case/Party/Permission/AuditLog) in apps/api/app/db/models.py; auth via cookie JWT + CSRF in core/deps.py; Celery app in app/worker.py (Redis broker); compose has db/redis/api/worker/web (no MinIO yet); design tokens + Shell in apps/web. Local libs: PyMuPDF, python-docx, Pillow, boto3, EasyOCR present; Tesseract binary absent locally (installed in Docker image).

Plan: (1) Document/DocumentPage/ProcessingJob models + migration 0003. (2) Storage interface: S3 (boto3/MinIO) + local fallback, SHA-256 keys. (3) Processing pipeline in app/processing.py: magic-byte validation, PDF text-vs-OCR per page, DOCX paragraphs, TXT decoding, image OCR via provider interface (Tesseract primary, EasyOCR optional, honest failure). (4) Celery task with retries/idempotent page upserts. (5) Documents API + frontend documents pages. (6) Tests incl. cross-org isolation. No Phase 3 features (no entities/facts/RAG).
