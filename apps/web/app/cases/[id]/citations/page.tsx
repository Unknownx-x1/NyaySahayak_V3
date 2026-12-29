"use client";
/* Case-scoped Citation Lab: every check linked to this case, each opening
 * the full six-dimension verification. Fixture-backed checks stay labelled. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell";
import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem, type DocItem } from "@/lib/api";
import {
  CITATION_DISCLAIMER, caseChecks, checkFromDocument, overallTone,
  type CitationCheck,
} from "@/lib/citations";

export default function CaseCitationsPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [checks, setChecks] = useState<CitationCheck[]>([]);
  const [docs, setDocs] = useState<DocItem[]>([]);
  const [docId, setDocId] = useState("");
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [caseR, checksR, docsR] = await Promise.all([
        api<{ case: CaseItem }>(`/cases/${id}`),
        caseChecks(id),
        api<{ documents: DocItem[] }>(`/cases/${id}/documents?per_page=100`),
      ]);
      setC(caseR.case); setChecks(checksR.checks); setDocs(docsR.documents);
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
    finally { setLoading(false); }
  }, [id]);
  useEffect(() => { load().catch((e) => setErr(e instanceof Error ? e.message : "Load failed.")); }, [load]);

  async function extract() {
    if (!docId || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await checkFromDocument(id, docId);
      setMsg(`Check ${r.run.overall_status}: ${r.run.items} citation(s) from ${r.document.name}.`);
      load().catch(() => {});
    } catch (e) { setErr(e instanceof Error ? e.message : "Extraction failed."); }
    setBusy(false);
  }

  return <Shell>
    <CaseNav id={id} current="citations" />
    <h1 className="mt-4 font-serif text-3xl">Citation Lab{c ? ` — ${c.title}` : ""}</h1>
    <p className="mt-1 text-sm text-[var(--ink-secondary)]">{CITATION_DISCLAIMER}</p>
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {msg && <p className="mt-3 text-sm">{msg}</p>}

    <section aria-label="Extract citations from a document" className="mt-6 rounded-[var(--radius-card)] border p-4">
      <h2 className="font-serif text-xl">Check a case document</h2>
      <div className="mt-2 flex max-w-xl gap-2">
        <select aria-label="Document" className={inputCls} value={docId} onChange={(e) => setDocId(e.target.value)}>
          <option value="">Select a document…</option>
          {docs.map((d) => <option key={d.id} value={d.id}>{d.original_filename}</option>)}
        </select>
        <Button onClick={extract} disabled={busy || !docId}>{busy ? "Checking…" : "Extract + verify"}</Button>
      </div>
      <p className="mt-2 text-sm"><Link className="underline" href="/citations">Open the global Citation Lab</Link> for manual submission and pasted text.</p>
    </section>

    <section aria-label="Case citation checks" className="mt-6">
      <h2 className="font-serif text-xl">Checks for this case ({checks.length})</h2>
      {loading && <p className="mt-2 text-sm" aria-busy="true">Loading checks…</p>}
      {!loading && checks.length === 0 && !err && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No citation checks yet.</p>}
      <ul className="mt-3 grid gap-2">{checks.map((ch) => (
        <li key={ch.id} className="rounded-[var(--radius-card)] border p-3 text-sm">
          <Link className="font-medium underline" href={`/citations/${ch.id}`}>{(ch.submitted_text || "Untitled check").slice(0, 100)}</Link>
          <span className="text-[var(--ink-secondary)]"> · {ch.overall_status} ({overallTone(ch.overall_status)}) · review {ch.review_status}</span>
          {ch.fixture_backed && <span className="ml-2 rounded-full border border-[var(--accent-copper-ink)] px-2 py-0.5 text-xs">Fixture-backed — not a legal authority</span>}
        </li>))}</ul>
    </section>
  </Shell>;
}
