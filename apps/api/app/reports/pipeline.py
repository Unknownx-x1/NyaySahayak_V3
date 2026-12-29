"""Phase 10 report generation pipeline.

REQUEST → VALIDATE → SNAPSHOT → RENDER → STORE → PERSIST.
Idempotent: an identical config against an unchanged fingerprint returns the
existing COMPLETED version instead of rendering again. A failed generation
marks only its own version FAILED and never moves the thread's latest
pointer, so the last good report always survives.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime

log = logging.getLogger(__name__)


def config_hash(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()


def create_thread(db, *, org_id: str, user_id: str, case_id: str,
                  report_type: str, title: str = "") -> object:
    from app.db.models import CaseReport
    thread = CaseReport(organization_id=org_id, case_id=case_id,
                        report_type=report_type, title=(title or "")[:300],
                        status="DRAFT", created_by=user_id)
    db.add(thread)
    db.commit()
    db.refresh(thread)
    return thread


def next_version_number(db, report_id: str) -> int:
    from app.db.models import ReportVersion
    top = (db.query(ReportVersion).filter_by(report_id=report_id)
           .order_by(ReportVersion.version_number.desc()).first())
    return (top.version_number + 1) if top else 1


def start_generation(db, report_id: str, config: dict, user_id: str) -> dict:
    """Validate config, create the pending GENERATING version, queue or run.
    Idempotent: identical config against an unchanged fingerprint reuses the
    existing COMPLETED version without creating a row."""
    from app.db.models import CaseReport, ReportVersion
    from app.reports.assemble import current_fingerprint
    from app.reports.types import normalize_config
    thread = db.get(CaseReport, report_id)
    if not thread:
        raise ValueError(f"Unknown report '{report_id}'.")
    if thread.status == "CANCELLED":
        return {"status": "cancelled"}
    cfg = normalize_config(config, thread.report_type)
    fp = current_fingerprint(db, thread.case_id)
    chash = config_hash(cfg)
    reuse = (db.query(ReportVersion)
             .filter_by(report_id=report_id, status="COMPLETED",
                        config_hash=chash, source_fingerprint=fp)
             .order_by(ReportVersion.version_number.desc()).first())
    if reuse is not None:
        thread.status = "COMPLETED"
        thread.latest_version_number = max(thread.latest_version_number, reuse.version_number)
        thread.stale = False
        thread.error_message = ""
        db.commit()
        return {"status": "reused", "version_number": reuse.version_number}
    version = ReportVersion(report_id=report_id, organization_id=thread.organization_id,
                            case_id=thread.case_id,
                            version_number=next_version_number(db, report_id),
                            status="GENERATING", config=cfg, config_hash=chash,
                            source_fingerprint=fp, generated_by=user_id)
    db.add(version)
    db.commit()
    thread.status = "QUEUED"
    thread.error_message = ""
    db.commit()
    return {"status": "started", "version_number": version.version_number,
            **queue_or_run(report_id, user_id, db=db)}


def generate_version(db, report_id: str, user_id: str) -> dict:
    """Render the pending GENERATING version synchronously. Returns a status
    dict; raises only for misuse (unknown report, nothing pending). Render
    failures are captured on the version row, never raised."""
    from app.db.models import CaseReport, ReportVersion
    from app.reports.assemble import build_snapshot
    from app.reports.content import build_blocks
    from app.reports.render_docx import render_docx
    from app.reports.render_pdf import render_pdf
    from app.storage import get_storage

    thread = db.get(CaseReport, report_id)
    if not thread:
        raise ValueError(f"Unknown report '{report_id}'.")
    if thread.status == "CANCELLED":
        return {"status": "cancelled"}
    version = (db.query(ReportVersion).filter_by(report_id=report_id, status="GENERATING")
               .order_by(ReportVersion.version_number.desc()).first())
    if version is None:
        raise ValueError(f"No pending generation for report '{report_id}'.")
    cfg = dict(version.config or {})
    thread.status = "GENERATING"
    db.commit()

    try:
        # Cancellation is cooperative: re-read the thread before heavy work.
        db.refresh(thread)
        if thread.status == "CANCELLED":
            version.status = "CANCELLED"
            db.commit()
            return {"status": "cancelled", "version_number": version.version_number}
        snapshot = build_snapshot(db, thread.case_id, cfg)
        # Fingerprint at snapshot time; if the case changed mid-render the
        # version records what it actually rendered.
        version.snapshot = snapshot
        version.source_fingerprint = snapshot.get("fingerprint", version.source_fingerprint)
        blocks = build_blocks(snapshot, cfg, {})
        meta = _meta(thread, snapshot, version.version_number, cfg)
        pdf_bytes, pdf_pages, font_note = render_pdf(blocks, meta)
        snapshot["pdf_font"] = font_note
        docx_bytes = render_docx(blocks, meta)
        storage = get_storage()
        pdf_key = f"reports/{thread.case_id}/{report_id}/v{version.version_number}.pdf"
        docx_key = f"reports/{thread.case_id}/{report_id}/v{version.version_number}.docx"
        storage.put(pdf_key, pdf_bytes, content_type="application/pdf")
        storage.put(docx_key, docx_bytes,
                    content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        # Integrity: read back and hash what storage actually holds.
        pdf_stored = storage.get(pdf_key)
        docx_stored = storage.get(docx_key)
        version.pdf_key = pdf_key
        version.docx_key = docx_key
        version.pdf_sha256 = hashlib.sha256(pdf_stored).hexdigest()
        version.docx_sha256 = hashlib.sha256(docx_stored).hexdigest()
        version.pdf_pages = pdf_pages
        version.section_order = list(cfg.get("sections", []))
        version.status = "COMPLETED"
        version.error_message = ""
        thread.status = "COMPLETED"
        thread.latest_version_number = version.version_number
        thread.stale = False
        thread.error_message = ""
        db.commit()
        return {"status": "completed", "version_number": version.version_number,
                "pdf_pages": pdf_pages,
                "pdf_sha256": version.pdf_sha256,
                "docx_sha256": version.docx_sha256}
    except Exception as e:
        log.exception("report generation failed: %s", e)
        db.rollback()
        version = db.get(ReportVersion, version.id)
        thread = db.get(CaseReport, report_id)
        if version is not None:
            version.status = "FAILED"
            version.error_message = str(e)[:2000]
        if thread is not None:
            # Never clobber the last good version pointer on failure.
            thread.status = "FAILED"
            thread.error_message = str(e)[:2000]
        db.commit()
        return {"status": "failed", "version_number": version.version_number if version else 0,
                "error": str(e)[:500]}


def refresh_stale(db, report_id: str) -> bool:
    """Recompute staleness of the thread's latest COMPLETED version."""
    from app.db.models import CaseReport, ReportVersion
    from app.reports.assemble import current_fingerprint
    thread = db.get(CaseReport, report_id)
    if not thread:
        raise ValueError(f"Unknown report '{report_id}'.")
    latest = (db.query(ReportVersion)
              .filter_by(report_id=report_id, status="COMPLETED")
              .order_by(ReportVersion.version_number.desc()).first())
    thread.latest_version_number = latest.version_number if latest else 0
    if latest is None:
        thread.stale = False
    else:
        thread.stale = latest.source_fingerprint != current_fingerprint(db, thread.case_id)
    db.commit()
    return thread.stale


def queue_or_run(report_id: str, user_id: str, db=None) -> dict:
    """Celery when the broker is up, inline otherwise — same contract as arena."""
    from app.arena.orchestrate import broker_up
    if broker_up():
        try:
            from app.worker import celery_app
            res = celery_app.send_task("generate_case_report", args=[report_id, user_id])
            if getattr(res, "id", ""):
                return {"queued": True, "task_id": res.id}
        except Exception as e:
            log.warning("report publish failed, running inline: %s", e)
    own = db is None
    if own:
        from app.db.session import SessionLocal
        db = SessionLocal()
    try:
        return {"queued": False, **generate_version(db, report_id, user_id)}
    finally:
        if own:
            db.close()


def _meta(thread, snapshot: dict, version_number: int, cfg: dict) -> dict:
    case = snapshot.get("case", {})
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "title": thread.title or "Case preparation report",
        "subtitle": case.get("title", ""),
        "footer_left": f"NyaySahayak · {case.get('case_number') or 'case report'}",
        "footer_right": f"{thread.report_type} · v{version_number}",
        "cover_rows": [
            ("Case", case.get("title", "")),
            ("Report type", thread.report_type),
            ("Version", str(version_number)),
            ("Generated", now),
            ("Source fingerprint", (snapshot.get("fingerprint") or "")[:16] + "…"),
            ("Sections", str(len(cfg.get("sections", [])))),
        ],
        "disclaimer": ("AI-assisted case preparation report. Verify facts, citations and "
                       "authorities against the sources listed in the Source index before reliance."),
    }
