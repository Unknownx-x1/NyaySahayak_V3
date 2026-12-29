"use client";
import Link from "next/link"; import { useParams } from "next/navigation"; import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell, inputCls } from "@/components/shell";
import { api, fileUrl, uploadWithProgress, type CaseItem, type DocItem } from "@/lib/api";
import { PROCESSING_STATES, formatBytes, statusMeta, validateFile } from "@/lib/documents";

type Pending = { key: number; name: string; size: number; progress: number; state: "uploading" | "error"; error?: string };
const ACTIVE = new Set(["UPLOADED", "QUEUED", "PROCESSING"]);

function ProcessingBadge({ status }: { status: string }) {
  const m = statusMeta(status);
  return <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium"><span aria-hidden="true" style={{ color: m.tone }}>●</span>{m.label}</span>;
}

export default function DocumentsPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [docs, setDocs] = useState<DocItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState(""); const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  const [pending, setPending] = useState<Pending[]>([]);
  const [drag, setDrag] = useState(false);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef(0);

  const load = useCallback(() => {
    const p = new URLSearchParams({ q, status, page: String(page), per_page: "20" });
    Promise.all([api<{ case: CaseItem }>(`/cases/${id}`), api<{ documents: DocItem[]; total: number }>(`/cases/${id}/documents?${p}`)])
      .then(([a, b]) => { setC(a.case); setDocs(b.documents); setTotal(b.total); })
      .catch((x) => setErr(x.message));
  }, [id, q, status, page]);

  useEffect(() => {
    const t = setTimeout(load, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, q]);
  useEffect(load, [load]);

  // Poll while any document is still processing.
  useEffect(() => {
    if (!docs || !docs.some((d) => ACTIVE.has(d.processing_status))) return;
    const t = setInterval(() => {
      const p = new URLSearchParams({ q, status, page: String(page), per_page: "20" });
      api<{ documents: DocItem[]; total: number }>(`/cases/${id}/documents?${p}`).then((b) => { setDocs(b.documents); setTotal(b.total); }).catch(() => {});
    }, 3000);
    return () => clearInterval(t);
  }, [docs, id, q, status, page]);

  async function send(files: FileList | File[]) {
    setErr(""); setMsg("");
    for (const f of Array.from(files)) {
      const problem = validateFile(f.name, f.size);
      if (problem) { setErr(problem); continue; }
      const key = ++keyRef.current;
      setPending((s) => [...s, { key, name: f.name, size: f.size, progress: 0, state: "uploading" }]);
      const form = new FormData(); form.append("file", f);
      try {
        const r = await uploadWithProgress<{ document: DocItem }>(`/cases/${id}/documents`, form, (pct) =>
          setPending((s) => s.map((x) => (x.key === key ? { ...x, progress: pct } : x))));
        setPending((s) => s.filter((x) => x.key !== key));
        setMsg(r.document.duplicate ? `"${f.name}" already exists in this case — showing the existing copy.` : `"${f.name}" uploaded. Text extraction is running.`);
        load();
      } catch (x) {
        setPending((s) => s.map((v) => (v.key === key ? { ...v, state: "error", error: x instanceof Error ? x.message : "Upload failed." } : v)));
      }
    }
  }

  async function retry(docId: string) {
    setErr("");
    try { await api(`/documents/${docId}/retry`, { method: "POST" }); setMsg("Processing restarted."); load(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Retry failed."); }
  }
  async function remove(doc: DocItem) {
    if (!confirm(`Delete "${doc.original_filename}"? The stored original and its extracted pages will be removed.`)) return;
    setErr("");
    try { await api(`/documents/${doc.id}`, { method: "DELETE" }); setMsg("Document deleted."); load(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Delete failed."); }
  }

  return <Shell>
    <p className="text-xs"><Link className="underline" href={`/cases/${id}`}>← Back to case</Link></p>
    <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="font-serif text-4xl">Documents</h1>{c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}</div>
      <Button variant="secondary" onClick={() => fileRef.current?.click()}>Upload files</Button>
    </div>
    <input ref={fileRef} type="file" multiple accept=".pdf,.docx,.txt,.jpg,.jpeg,.png,.tif,.tiff" className="sr-only" aria-label="Choose files to upload" onChange={(e) => { if (e.target.files) send(e.target.files); e.target.value = ""; }} />

    <div
      role="button" tabIndex={0} aria-label="Drop files here to upload"
      onKeyDown={(e) => { if (e.key === "Enter") fileRef.current?.click(); }}
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); if (e.dataTransfer.files.length) send(e.dataTransfer.files); }}
      className={`mt-6 rounded-[var(--radius-card)] border border-dashed p-8 text-center text-sm ${drag ? "border-[var(--accent-primary)] bg-white" : "border-[var(--line-default)] bg-[var(--surface-raised)]"}`}>
      <p className="font-medium">{drag ? "Drop to upload" : "Drag & drop case files here, or use the upload button"}</p>
      <p className="mt-1 text-xs text-[var(--ink-secondary)]">PDF · DOCX · TXT · JPG · PNG · TIFF — up to 25 MB each. Originals are stored securely; text is extracted page by page.</p>
    </div>

    {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

    {pending.length > 0 && <ul className="mt-4 grid gap-2" aria-label="Uploads in progress">{pending.map((p) => <li key={p.key} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm">
      <div className="flex justify-between"><span className="font-medium">{p.name}</span><span className="font-mono text-xs">{formatBytes(p.size)}</span></div>
      {p.state === "uploading" ? <><div className="mt-2 h-1.5 rounded bg-[var(--surface-sunken)]" role="progressbar" aria-valuenow={p.progress} aria-valuemin={0} aria-valuemax={100} aria-label={`Uploading ${p.name}`}><div className="h-full rounded bg-[var(--accent-primary)]" style={{ width: `${p.progress}%` }} /></div><p className="mt-1 text-xs text-[var(--ink-secondary)]">{p.progress}% uploaded</p></>
        : <p className="mt-1 text-xs text-[var(--status-contradicted)]">{p.error} <button className="underline" onClick={() => setPending((s) => s.filter((x) => x.key !== p.key))}>Dismiss</button></p>}
    </li>)}</ul>}

    <div className="mt-6 flex flex-wrap gap-3">
      <input aria-label="Search documents" placeholder="Search filenames…" className={`${inputCls} max-w-xs`} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      <select aria-label="Processing status" className={inputCls.replace("w-full", "w-auto")} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
        <option value="">All statuses</option>{PROCESSING_STATES.map((s) => <option key={s} value={s}>{statusMeta(s).label}</option>)}
      </select>
    </div>

    {docs === null && !err && <p className="mt-6 text-sm" aria-busy="true">Loading documents…</p>}
    {docs && docs.length === 0 && pending.length === 0 && <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">No documents yet</p><p className="mt-1 text-sm text-[var(--ink-secondary)]">Upload the plaint, written statement, or exhibits to begin. Extraction preserves page order and records the method used per page.</p></div>}
    {docs && docs.length > 0 && <div className="mt-4 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]"><table className="w-full min-w-[720px] text-left text-sm">
      <thead className="bg-[var(--surface-sunken)]"><tr><th className="p-3">Document</th><th className="p-3">Type</th><th className="p-3">Pages</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr></thead>
      <tbody>{docs.map((d) => <tr key={d.id} className="border-t border-[var(--line-default)]">
        <td className="p-3"><Link className="font-medium underline" href={`/cases/${id}/documents/${d.id}`}>{d.original_filename}</Link><p className="font-mono text-xs text-[var(--ink-secondary)]">{formatBytes(d.file_size)} · uploaded {d.created_at ? new Date(d.created_at).toLocaleDateString() : "—"}</p>{d.processing_error ? <p className="mt-1 text-xs text-[var(--status-contradicted)]">{d.processing_error.slice(0, 160)}</p> : null}</td>
        <td className="p-3 font-mono text-xs">{d.file_extension}</td>
        <td className="p-3 font-mono text-xs">{d.page_count || "—"}</td>
        <td className="p-3"><ProcessingBadge status={d.processing_status} /></td>
        <td className="p-3"><div className="flex flex-wrap gap-2 text-xs">
          <a className="underline" href={fileUrl(`/documents/${d.id}/preview`)} target="_blank" rel="noreferrer">Preview</a>
          <a className="underline" href={fileUrl(`/documents/${d.id}/download`)}>Download</a>
          {d.processing_status === "FAILED" || d.processing_status === "PARTIALLY_COMPLETED" ? <button className="underline" onClick={() => retry(d.id)}>Retry</button> : null}
          <button className="underline" onClick={() => remove(d)}>Delete</button>
        </div></td>
      </tr>)}</tbody></table></div>}
    {total > 20 && <div className="mt-4 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button><span>Page {page} of {Math.ceil(total / 20)}</span><Button variant="secondary" disabled={page * 20 >= total} onClick={() => setPage((p) => p + 1)}>Next</Button></div>}
    <p className="mt-8 text-xs text-[var(--ink-secondary)]">Previews and downloads are served by the backend after verifying your access to this case — there are no public document URLs. AI assistance — not a substitute for professional legal judgment.</p>
  </Shell>;
}
