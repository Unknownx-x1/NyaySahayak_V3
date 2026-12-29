# Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| API refuses to start in production | Placeholder `SECRET_KEY` | Set a strong `SECRET_KEY` |
| `document.processing.failed` | Corrupt/oversized file, OCR missing | Check `processing_error`, file cap `MAX_UPLOAD_MB`; re-upload or retry |
| Extraction stuck `QUEUED` | Broker down | Worker falls back to inline; check `redis` health, then retry |
| Extraction `FAILED` then retry fails | (Fixed) partial rows | Phase 11 fix clears run items on re-entry; if seen, file a bug |
| Graph/evidence/timeline stale | New docs or extractions | Regenerate; old snapshots stay readable, never rewritten |
| Report `FAILED` | Render error | Last COMPLETED version still served; inspect version error, regenerate |
| Arena agent `TIMED_OUT`/`FAILED` | Provider down | Surviving agents persist; rerun only the failed role |
| RAG says insufficient evidence | No indexed chunks / low lexical overlap | Check index version on the conversation vs case version; reindex |
| `alembic` multiple heads | Branched migration | Merge before deploying; CI runs `upgrade head` |
| 403 `csrf_failed` on API clients | Missing bearer header | Send `Authorization` header (cookie-ambient browsers need the CSRF pair) |
