"use client";
/* Citation Lab dashboard: workflow counts, two submission workflows
 * (manual check, extract-from-text), recent checks. Counts are workflow
 * states, never legal accuracy scores. */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls, labelCls } from "@/components/shell";
import {
  CITATION_DISCLAIMER, checkFromDocument, checkFromText, createCheck,
  isFailureStatus, listChecks, overallTone,
  type CitationCheck,
} from "@/lib/citations";

function Tone({ tone, label }: { tone: string; label: string }) {
  const color = tone === "verified" ? "var(--status-verified)" : tone === "contradicted" ? "var(--status-contradicted)" : tone === "disputed" ? "var(--status-disputed)" : "var(--ink-secondary)";
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium">
      <span aria-hidden="true" style={{ color }}>●</span>{label}
    </span>
  );
}

const EMPTY_FORM = {
  case_title: "", court: "", citation: "", year: "",
  case_number: "", paragraph_ref: "", statute_title: "",
  section: "", quotation: "", proposition: "",
};

export default function CitationLabHome() {
  const [checks, setChecks] = useState<CitationCheck[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [pending, setPending] = useState(0);
  const [form, setForm] = useState(EMPTY_FORM);
  const [text, setText] = useState("");
  const [caseId, setCaseId] = useState("");
  const [docId, setDocId] = useState("");
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const r = await listChecks({});
    setChecks(r.checks); setCounts(r.counts); setPending(r.pending_reviews);
    setLoading(false);
  }, []);
  useEffect(() => { load().catch((e) => { setErr(e instanceof Error ? e.message : "Load failed."); setLoading(false); }); }, [load]);

  function set(k: string, v: string) { setForm((p) => ({ ...p, [k]: v })); }
  const manualEmpty = Object.values(form).every((v) => !v.trim());

  async function submitManual() {
    if (busy || manualEmpty) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const { check } = await createCheck({ citation: { ...form }, quotation: form.quotation, proposition: form.proposition });
      setMsg(`Check created: ${check.overall_status}.`);
      setForm(EMPTY_FORM); await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Check failed."); }
    setBusy(false);
  }

  async function submitText() {
    if (!text.trim() || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await checkFromText({ text: text.trim() });
      setMsg(`Extracted ${r.run.items} citation(s): ${r.check.overall_status}.`);
      setText(""); await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Extraction failed."); }
    setBusy(false);
  }

  async function submitDocument() {
    if (!caseId.trim() || !docId.trim() || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await checkFromDocument(caseId.trim(), docId.trim());
      setMsg(`Document “${r.document.name}”: ${r.run.items} citation(s), ${r.check.overall_status}.`);
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Document check failed."); }
    setBusy(false);
  }

  return (
    <Shell>
      <h1 className="font-serif text-3xl">Citation Lab</h1>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">{CITATION_DISCLAIMER}</p>

      <section aria-label="Verification overview" className="mt-4 grid gap-2 sm:grid-cols-4">
        <div className="rounded-[var(--radius-card)] border p-3"><p className="text-2xl">{checks.length}</p><p className="text-xs">Total checks</p></div>
        <div className="rounded-[var(--radius-card)] border p-3"><p className="text-2xl">{pending}</p><p className="text-xs">Pending reviews</p></div>
        <div className="rounded-[var(--radius-card)] border p-3"><p className="text-2xl">{counts["VERIFIED"] ?? 0}</p><p className="text-xs">Verified</p></div>
        <div className="rounded-[var(--radius-card)] border p-3"><p className="text-2xl">{counts["FAILED_VERIFICATION"] ?? 0}</p><p className="text-xs">Failed verification</p></div>
      </section>
      {(counts["SOURCE_UNAVAILABLE"] ?? 0) > 0 && (
        <p className="mt-2 text-sm text-[var(--ink-secondary)]">{counts["SOURCE_UNAVAILABLE"]} check(s) could not reach their source.</p>
      )}

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <section aria-label="Check a citation manually" className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
          <h2 className="font-serif text-xl">A. Check a citation</h2>
          <div className="mt-3 grid gap-3">
            <label className={labelCls}>Case title<input className={inputCls} value={form.case_title} onChange={(e) => set("case_title", e.target.value)} /></label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className={labelCls}>Court<input className={inputCls} value={form.court} onChange={(e) => set("court", e.target.value)} /></label>
              <label className={labelCls}>Year<input className={inputCls} value={form.year} onChange={(e) => set("year", e.target.value)} /></label>
            </div>
            <label className={labelCls}>Citation<input className={inputCls} value={form.citation} onChange={(e) => set("citation", e.target.value)} placeholder="2021 INSC 000" /></label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className={labelCls}>Case number<input className={inputCls} value={form.case_number} onChange={(e) => set("case_number", e.target.value)} /></label>
              <label className={labelCls}>Paragraph ref<input className={inputCls} value={form.paragraph_ref} onChange={(e) => set("paragraph_ref", e.target.value)} /></label>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className={labelCls}>Statute title<input className={inputCls} value={form.statute_title} onChange={(e) => set("statute_title", e.target.value)} /></label>
              <label className={labelCls}>Section<input className={inputCls} value={form.section} onChange={(e) => set("section", e.target.value)} /></label>
            </div>
            <label className={labelCls}>Quotation<textarea className={inputCls} rows={3} value={form.quotation} onChange={(e) => set("quotation", e.target.value)} /></label>
            <label className={labelCls}>Legal proposition<textarea className={inputCls} rows={3} value={form.proposition} onChange={(e) => set("proposition", e.target.value)} /></label>
            <div><Button onClick={submitManual} disabled={busy || manualEmpty}>{busy ? "Verifying…" : "Verify citation"}</Button></div>
            {manualEmpty && <p className="text-xs text-[var(--ink-secondary)]">Fill in at least one field — citation, quotation, or proposition — to run a check.</p>}
          </div>
        </section>
        <section aria-label="Extract from text" className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
          <h2 className="font-serif text-xl">B. Extract from text</h2>
          <div className="mt-3 grid gap-3">
            <label className={labelCls}>Paste legal text<textarea className={inputCls} rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste a memo, draft, or judgment excerpt…" /></label>
            <div><Button onClick={submitText} disabled={busy || !text.trim()} variant="secondary">{busy ? "Extracting…" : "Extract & verify"}</Button></div>
            <p className="text-xs text-[var(--ink-secondary)]">Original text and character offsets are preserved; nothing is rewritten.</p>
          </div>
        </section>
      </div>
      <section aria-label="Check a case document" className="mt-4 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
        <h2 className="font-serif text-xl">C. Check a case document</h2>
        <div className="mt-3 flex flex-col gap-2 sm:flex-row">
          <label className={labelCls}>Case id<input aria-label="Case id" className={inputCls} value={caseId} onChange={(e) => setCaseId(e.target.value)} /></label>
          <label className={labelCls}>Document id<input aria-label="Document id" className={inputCls} value={docId} onChange={(e) => setDocId(e.target.value)} /></label>
          <div className="flex items-end"><Button onClick={submitDocument} disabled={busy || !caseId.trim() || !docId.trim()} variant="secondary">{busy ? "Checking…" : "Extract & verify"}</Button></div>
        </div>
        <p className="mt-2 text-xs text-[var(--ink-secondary)]">Uses processed pages and extracted legal references; the document is never duplicated.</p>
      </section>
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
      {msg && <p role="status" className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}

      <section aria-label="Recent checks" className="mt-6">
        <h2 className="font-serif text-xl">Recent checks</h2>
        {loading && <p className="mt-2 text-sm" aria-busy="true">Loading…</p>}
        <ul className="mt-3 grid gap-2">
          {checks.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-card)] border p-3 text-sm">
              <span>
                <Link className="underline" href={`/citations/${c.id}`}>
                  {(c.submitted_text || `${c.authority_kind} citation`).slice(0, 90) || "Citation check"}
                </Link>
                <span className="ml-2 text-xs text-[var(--ink-secondary)]">{c.overall_status}{c.fixture_backed ? " · fixture" : ""}</span>
              </span>
              <Tone tone={overallTone(c.overall_status)} label={isFailureStatus(c.overall_status) ? "Needs attention" : c.overall_status} />
            </li>
          ))}
        </ul>
        {!loading && checks.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No checks yet. Submit a citation above.</p>}
      </section>
    </Shell>
  );
}
