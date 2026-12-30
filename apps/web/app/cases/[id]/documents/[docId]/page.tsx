"use client";
import Link from "next/link"; import { useParams } from "next/navigation"; import { useCallback, useEffect, useState } from "react";
import { Button, buttonClassName } from "@nyaysahayak/ui"; import { Shell } from "@/components/shell";
import { api, fileUrl, type DocItem, type DocPage } from "@/lib/api";
import { formatBytes, methodLabel, statusMeta } from "@/lib/documents";

export default function DocumentDetailPage() {
  const { id, docId } = useParams<{ id: string; docId: string }>();
  const [doc, setDoc] = useState<DocItem | null>(null);
  const [pages, setPages] = useState<DocPage[] | null>(null);
  const [at, setAt] = useState(1);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState(""); const [previewErr, setPreviewErr] = useState(false);
  const canPreview = doc && [".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"].includes(doc.file_extension);

  const load = useCallback(() => {
    Promise.all([api<{ document: DocItem }>(`/documents/${docId}`), api<{ pages: DocPage[] }>(`/documents/${docId}/pages`)])
      .then(([a, b]) => {
        setDoc(a.document); setPages(b.pages);
        // citation deep links (?page=N) jump to the cited page on load
        const n = Number(new URLSearchParams(window.location.search).get("page"));
        if (Number.isInteger(n) && n >= 1 && b.pages.some((p) => p.page_number === n)) setAt(n);
      })
      .catch((x) => setErr(x.message));
  }, [docId]);
  useEffect(load, [load]);

  const page = pages?.find((p) => p.page_number === at) ?? null;
  const totalPages = pages?.length ?? 0;

  async function retry() {
    setErr("");
    try { await api(`/documents/${docId}/retry`, { method: "POST" }); setMsg("Processing restarted."); load(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Retry failed."); }
  }
  async function remove() {
    if (!confirm(`Delete "${doc?.original_filename}"? The stored original and its extracted pages will be removed.`)) return;
    setErr("");
    try { await api(`/documents/${docId}`, { method: "DELETE" }); window.location.href = `/cases/${id}/documents`; }
    catch (x) { setErr(x instanceof Error ? x.message : "Delete failed."); }
  }

  if (err && !doc) return <Shell><p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p><Link className="underline" href={`/cases/${id}/documents`}>Back to documents</Link></Shell>;
  if (!doc) return <Shell><p aria-busy="true" className="text-sm">Loading document…</p></Shell>;
  const meta = statusMeta(doc.processing_status);

  return <Shell>
    <p className="text-xs"><Link className="underline" href={`/cases/${id}/documents`}>← Back to documents</Link></p>
    <p className="mt-2 font-mono text-xs text-[var(--accent-copper-ink)]">{doc.file_extension.toUpperCase().slice(1)} · {formatBytes(doc.file_size)} · {doc.page_count || "—"} pages</p>
    <h1 className="mt-1 font-serif text-3xl break-words">{doc.original_filename}</h1>
    {msg && <p className="mt-2 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-2 text-sm text-[var(--status-contradicted)]">{err}</p>}

    <dl className="mt-4 grid max-w-3xl gap-2 text-sm sm:grid-cols-2">
      <div className="flex justify-between border-b border-[var(--line-default)] py-1.5"><dt className="text-[var(--ink-secondary)]">Status</dt><dd className="font-medium" style={{ color: meta.tone }}>{meta.label}</dd></div>
      <div className="flex justify-between border-b border-[var(--line-default)] py-1.5"><dt className="text-[var(--ink-secondary)]">Uploaded</dt><dd className="font-mono text-xs">{doc.created_at ? new Date(doc.created_at).toLocaleString() : "—"}</dd></div>
      <div className="flex justify-between border-b border-[var(--line-default)] py-1.5"><dt className="text-[var(--ink-secondary)]">Checksum</dt><dd className="font-mono text-xs" title={doc.sha256_checksum}>sha256:{doc.sha256_checksum.slice(0, 12)}…</dd></div>
      <div className="flex justify-between border-b border-[var(--line-default)] py-1.5"><dt className="text-[var(--ink-secondary)]">Processed</dt><dd className="font-mono text-xs">{doc.processed_at ? new Date(doc.processed_at).toLocaleString() : "—"}</dd></div>
    </dl>
    {doc.processing_error && <p role="alert" className="mt-3 max-w-3xl rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm text-[var(--status-contradicted)]">{doc.processing_error}</p>}

    <div className="mt-4 flex flex-wrap gap-3">
      {canPreview && <a href={fileUrl(`/documents/${doc.id}/preview`)} target="_blank" rel="noreferrer" className={buttonClassName("secondary")}>Open original</a>}
      <a href={fileUrl(`/documents/${doc.id}/download`)} className={buttonClassName("secondary")}>Download</a>
      {(doc.processing_status === "FAILED" || doc.processing_status === "PARTIALLY_COMPLETED") && <Button onClick={retry}>Retry processing</Button>}
      <Button variant="danger" onClick={remove}>Delete</Button>
    </div>

    <section className="mt-8 grid gap-6 lg:grid-cols-2">
      <div>
        <h2 className="font-semibold">Extracted text {totalPages > 0 && <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">· page {at} of {totalPages}</span>}</h2>
        {pages === null && <p className="mt-2 text-sm" aria-busy="true">Loading pages…</p>}
        {pages !== null && pages.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No pages yet — processing may still be running, or every page failed. Use Retry above once the service is healthy.</p>}
        {page && <>
          <div className="mt-3 flex items-center gap-2 text-sm">
            <Button variant="secondary" disabled={at <= 1} onClick={() => setAt(at - 1)}>Previous</Button>
            <label className="sr-only" htmlFor="page-jump">Go to page</label>
            <select id="page-jump" className="rounded-[var(--radius-control)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-2 py-1.5 text-sm" value={at} onChange={(e) => setAt(Number(e.target.value))}>
              {(pages ?? []).map((p) => <option key={p.page_number} value={p.page_number}>Page {p.page_number}</option>)}
            </select>
            <Button variant="secondary" disabled={at >= totalPages} onClick={() => setAt(at + 1)}>Next</Button>
          </div>
          <p className="mt-3 font-mono text-xs text-[var(--accent-copper-ink)]">p.{page.page_number} · {methodLabel(page.extraction_method)}{page.ocr_confidence != null ? ` · confidence ${(page.ocr_confidence * 100).toFixed(0)}%` : ""} · {page.processing_status}</p>
          {page.error_message && <p className="mt-2 text-xs text-[var(--status-contradicted)]">{page.error_message}</p>}
          {page.extracted_text
            ? <article className="mt-2 max-h-[480px] overflow-y-auto whitespace-pre-wrap rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-[15px] leading-7">{page.extracted_text}</article>
            : <p className="mt-2 rounded-[var(--radius-card)] border border-[var(--line-default)] p-4 text-sm text-[var(--ink-secondary)]">No readable text on this page.</p>}
        </>}
      </div>
      <div>
        <h2 className="font-semibold">Original</h2>
        {canPreview && !previewErr && doc.file_extension === ".pdf" && <iframe title={`Original PDF: ${doc.original_filename}`} src={fileUrl(`/documents/${doc.id}/preview`)} onError={() => setPreviewErr(true)} className="mt-3 h-[520px] w-full rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)]" />}
        {canPreview && !previewErr && doc.file_extension !== ".pdf" && <img src={fileUrl(`/documents/${doc.id}/preview`)} alt={`Original image: ${doc.original_filename}`} onError={() => setPreviewErr(true)} className="mt-3 max-h-[520px] w-full rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] object-contain" />}
        {canPreview && previewErr && <p role="alert" className="mt-3 rounded-[var(--radius-card)] border border-[var(--line-default)] p-4 text-sm text-[var(--status-contradicted)]">The original could not be loaded — the session may have expired or access was denied. <a className="underline" href={fileUrl(`/documents/${doc.id}/download`)}>Try downloading it</a>, or sign in again.</p>}
        {!canPreview && <p className="mt-3 rounded-[var(--radius-card)] border border-[var(--line-default)] p-4 text-sm text-[var(--ink-secondary)]">Browser preview is not available for {doc.file_extension} files — use Download to open the original. The extracted text on the left preserves paragraph order.</p>}
      </div>
    </section>
    <p className="mt-8 text-xs text-[var(--ink-secondary)]">Page numbers start at 1. For DOCX and TXT files, pages are logical chunks — never fabricated physical page numbers. Entity and fact extraction live under Intelligence.</p>
  </Shell>;
}
