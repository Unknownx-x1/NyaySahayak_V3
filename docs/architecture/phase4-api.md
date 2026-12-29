# Phase 4 API — Conversations, Answers, Index

Base: `/api/v1`. Errors use the standard envelope. Mutations need CSRF + rate limits.
Conversations are owner-scoped: another user's (or another org's) id returns 404.

## Conversations

- `POST /cases/{case_id}/conversations` `{title?}` -> 201 `{conversation}` (view access)
- `GET /cases/{case_id}/conversations?page&per_page` -> `{total, page, per_page, conversations[]}`
  (own conversations only; each has `messages` count + current `index_version`)
- `GET /conversations/{id}` -> `{conversation}`
- `PATCH /conversations/{id}` `{title}` -> renamed
- `DELETE /conversations/{id}` -> `{deleted: true}` (cascades messages + citations, audited)

## Ask & answers

- `POST /conversations/{id}/messages` `{question (3..2000 chars)}` -> 201 `{message}`
  Runs the full pipeline synchronously (bounded). The assistant message carries:
  `answer{answer, key_points, citations[], limitations, epistemic_notes, insufficient_evidence}`,
  `sources{trace, debug, query, engine}`, `model`, `index_version`, `stale`.
- `GET /conversations/{id}/messages?page&per_page` -> `{total, messages[], index_version}`
  (ascending; each message has `stale` computed against the current index version)
- `GET /answers/{message_id}` -> `{message_id, answer, stale, citations[]}`
  (assistant messages only; citation rows persist doc name/page/quote/method)
- `GET /answers/{message_id}/citations` -> `{message_id, citations[], stale}`

Citation object: `{id, chunk_id, document_id, document_name, page_number, quote_text,
retrieval_method, supports_points[]}`. Frontend deep-links to
`/cases/{caseId}/documents/{document_id}?page={page_number}`.

## Index lifecycle

- `POST /cases/{case_id}/index` (edit access) -> 202 `{queued[{document_id, task_id}],
  inline[{document_id, status, chunks}], status}` — per-doc Celery `index_document` tasks
  when the broker is up, inline otherwise. Also auto-queued after successful page extraction.
- `GET /cases/{case_id}/index/status` -> `{version, documents, chunks, embedded,
  per_document[{document_id, filename, processing_status, chunks, embedded, indexed}]}`

Answers rendered from an older `index_version` than the current status are flagged
`stale: true` in both the message list and the answer endpoints.
