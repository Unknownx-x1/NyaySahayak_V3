"use client";
import Link from "next/link"; import { useParams } from "next/navigation"; import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell } from "@/components/shell";
import { api, type CaseItem, type IntelSummary } from "@/lib/api";
import { INTEL_KINDS, reviewMeta } from "@/lib/intelligence";

export default function IntelligencePage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [sum, setSum] = useState<IntelSummary | null>(null);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([api<{ case: CaseItem }>(`/cases/${id}`), api<IntelSummary>(`/cases/${id}/intelligence`)])
      .then(([a, b]) => { setC(a.case); setSum(b); })
      .catch((x) => setErr(x.message));
  }, [id]);
  useEffect(load, [load]);

  // Poll while any run is still active.
  useEffect(() => {
    if (!sum || !sum.per_document.some((d) => d.run && ["QUEUED", "RUNNING"].includes(d.run.status))) return;
    const t = setInterval(() => api<IntelSummary>(`/cases/${id}/intelligence`).then(setSum).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [sum, id]);

  async function extract(docId: string) {
    setErr(""); setMsg(""); setBusy(docId);
    try {
      await api(`/documents/${docId}/extract`, { method: "POST" });
      setMsg("Extraction started. The worker processes the document in the background.");
      load();
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not start extraction."); }
    finally { setBusy(null); }
  }

  const totals = sum?.totals ?? {};
  return <Shell>
    <nav aria-label="Case sections" className="flex gap-2 border-b border-[var(--line-default)] pb-2 text-sm">
      <Link className="underline" href={`/cases/${id}`}>Overview</Link>
      <Link className="underline" href={`/cases/${id}/documents`}>Documents</Link>
      <span aria-current="page" className="font-medium text-[var(--accent-primary)]">Intelligence</span>
      <Link className="underline" href={`/cases/${id}/arena`}>Courtroom Arena</Link>
      <Link className="underline" href={`/cases/${id}/graph`}>Case Graph</Link>
      <Link className="underline" href={`/cases/${id}/evidence`}>Evidence</Link>
      <Link className="underline" href={`/cases/${id}/timeline`}>Timeline</Link>
      <Link className="underline" href={`/cases/${id}/chat`}>Ask Case</Link>
    </nav>
    <div className="mt-4"><h1 className="font-serif text-4xl">Case intelligence</h1>
      {c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}</div>
    {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {!sum && !err && <p className="mt-6 text-sm" aria-busy="true">Loading intelligence…</p>}
    {sum && <>
      <div className="mt-6 grid gap-4 sm:grid-cols-4">
        <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Documents extracted</p><p className="mt-2 font-serif text-4xl">{sum.documents_extracted}<span className="text-lg text-[var(--ink-secondary)]">/{sum.documents_total}</span></p></div>
        <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Entities</p><p className="mt-2 font-serif text-4xl">{totals.entities ?? 0}</p></div>
        <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Facts</p><p className="mt-2 font-serif text-4xl">{totals.facts ?? 0}</p></div>
        <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Pending review</p><p className="mt-2 font-serif text-4xl" style={{ color: sum.pending_reviews ? "var(--status-disputed)" : undefined }}>{sum.pending_reviews}</p></div>
      </div>
      <nav aria-label="Intelligence sections" className="mt-6 flex flex-wrap gap-2">
        {INTEL_KINDS.map((k) => <Link key={k.slug} href={`/cases/${id}/intelligence/${k.slug}`} className="rounded-[var(--radius-control)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-3 py-1.5 text-sm hover:bg-[var(--surface-sunken)]">{k.label} <span className="font-mono text-xs text-[var(--ink-secondary)]">{totals[k.slug.replace("-", "_")] ?? totals[k.slug] ?? 0}</span></Link>)}
      </nav>
      <section className="mt-8"><h2 className="font-semibold">Documents</h2>
        {sum.per_document.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No documents yet. <Link className="underline" href={`/cases/${id}/documents`}>Upload a document</Link> to begin extraction.</p>}
        <ul className="mt-3 grid gap-2">{sum.per_document.map((d) => {
          const active = d.run && ["QUEUED", "RUNNING"].includes(d.run.status);
          return <li key={d.document_id} className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm">
            <div><Link className="font-medium underline" href={`/cases/${id}/documents/${d.document_id}`}>{d.filename}</Link>
              <p className="mt-0.5 text-xs text-[var(--ink-secondary)]">{d.run ? <span style={{ color: reviewMeta(d.run.status === "COMPLETED" ? "ACCEPTED" : d.run.status === "FAILED" ? "REJECTED" : "PENDING_REVIEW").tone }}>{d.run.status} · {d.run.engine}</span> : "Not yet extracted"}</p></div>
            <Button variant="secondary" disabled={busy === d.document_id || !!active} onClick={() => extract(d.document_id)}>{active ? "Extracting…" : d.run ? "Re-extract" : "Extract"}</Button>
          </li>;
        })}</ul></section>
      <p className="mt-8 text-xs text-[var(--ink-secondary)]">Extraction combines a deterministic rules baseline with an optional LLM pass. Every item links to its source document and page; nothing here is a legal finding. Review items before relying on them.</p>
    </>}
  </Shell>;
}
