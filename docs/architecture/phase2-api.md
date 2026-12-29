# Phase 2 API Contract (`/api/v1`)

All endpoints require authentication; case-scoped reads need case access, mutations need
edit rights (org member above viewer, or case permission ≥ edit).

| Method & path | Purpose | Notes |
|---|---|---|
| `POST /cases/{id}/documents` | Upload (multipart `file` + `category` form field) | 201; `{document, duplicate?}`; 413 oversize, 422 bad type/mismatch |
| `GET /cases/{id}/documents?q=&status=&page=&per_page=` | List + search + status filter | Paginated `{documents, total, page, per_page}` |
| `GET /documents/{id}` | Metadata | Includes `processing_status`, `page_count`, `processing_error` |
| `GET /documents/{id}/status` | Processing status + latest job | For polling |
| `GET /documents/{id}/pages` | Page-level text + extraction metadata | Ordered by `page_number` |
| `GET /documents/{id}/preview` | Inline original | `Content-Disposition: inline`, private no-store |
| `GET /documents/{id}/download` | Attachment original | Audited as `document.downloaded` |
| `POST /documents/{id}/retry` | Requeue processing (edit rights) | 409 past retry budget |
| `DELETE /documents/{id}` | Delete record + stored object (edit rights) | Audited as `document.deleted` |

Errors keep the Phase 1 envelope `{error: {code, message}}`. No storage keys, bucket
names, or internal paths appear in responses. New audit actions: `document.uploaded`,
`document.processing.started/completed/failed`, `document.retried`,
`document.downloaded`, `document.deleted`.
