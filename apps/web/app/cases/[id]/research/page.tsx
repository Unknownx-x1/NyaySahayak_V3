"use client";
/* Case-specific legal research: case context (allegations, never decided law)
 * improves retrieval; external authorities stay distinct from case evidence. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem } from "@/lib/api";
import {
  DISCLAIMER, getReport, listReports, listJudgments, runQuery,
  saveAuthority, savedForCase,
  type JudgmentCard, type ResearchReport,
} from "@/lib/research";
import { caseChecks } from "@/lib/citations";

export default function CaseResearchPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [q, setQ] = useState("");
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [judgments, setJudgments] = useState<JudgmentCard[]>([]);
  const [history, setHistory] = useState<{ id: string; question: string }[]>([]);
  const [saved, setSaved] = useState<{ id: string; title: string; authority_kind: string; authority_id: string }[]>([]);
  const [labChecks, setLabChecks] = useState<{ id: string; overall_status: string }[]>([]);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [caseR, histR, savedR] = await Promise.all([
      api<{ case: CaseItem }>(`/cases/${id}`),
      listReports({ case_id: id }).catch(() => ({ reports: [], total: 0 })),
      savedForCase(id).catch(() => ({ saved: [], total: 0 })),
    ]);
    setC(caseR.case);
    setHistory(histR.reports.map((r) => ({ id: r.id, question: r.question })));
    setSaved(savedR.saved.map((s) => ({ id: s.id, title: s.title, authority_kind: s.authority_kind, authority_id: s.authority_id })));
    caseChecks(id).then((r) => setLabChecks(r.checks)).catch(() => {});
  }, [id]);
  useEffect(() => { load().catch((e) => setErr(e instanceof Error ? e.message : "Load failed.")); }, [load]);

  async function ask() {
    if (!q.trim() || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await runQuery({ question: q.trim(), case_id: id });
      setReport(r.report);
      const ju = await listJudgments({ q: q.trim() });
      setJudgments(ju.judgments.slice(0, 8));
      setHistory((p) => [{ id: r.report.id, question: q.trim() }, ...p].slice(0, 10));
    } catch (e) { setErr(e instanceof Error ? e.message : "Research failed."); }
    setBusy(false);
  }

  async function openReport(rid: string) {
    try { setReport((await getReport(rid)).report); } catch (e) { setErr(e instanceof Error ? e.message : "Open failed."); }
  }

  async function save(jid: string) {
    try {
      await saveAuthority(id, "judgment", jid, "Saved from case research");
      const s = await savedForCase(id);
      setSaved(s.saved.map((x) => ({ id: x.id, title: x.title, authority_kind: x.authority_kind, authority_id: x.authority_id })));
      setMsg("Authority saved to this case (external — not case evidence).");
    } catch (e) { setErr(e instanceof Error ? e.message : "Save failed."); }
  }

  return (
    <Shell>
      <CaseNav id={id} current="research" />
      <h1 className="mt-1 font-serif text-3xl">Case research{c ? ` — ${c.title}` : ""}</h1>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">{DISCLAIMER} Case allegations inform retrieval; they are not treated as decided law.</p>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
        <input aria-label="Case research question" className={inputCls} value={q}
          onChange={(e) => setQ(e.target.value)} placeholder="e.g. Supreme Court authorities on the limitation argument…"
          onKeyDown={(e) => { if (e.key === "Enter") ask(); }} />
        <Button onClick={ask} disabled={busy}>{busy ? "Researching…" : "Research"}</Button>
      </div>
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
      {msg && <p role="status" className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}

      {report && (
        <section aria-label="Research report" className="mt-6 rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-xl">Report</h2>
          <p className="mt-1 text-xs text-[var(--ink-secondary)]">{report.research_timestamp ?? ""} · {report.engine}</p>
          <p className="mt-2 text-sm">{report.synthesis}</p>
          {report.citations.map((cit, i) => (
            <blockquote key={i} className="mt-2 border-l-2 pl-3 text-sm">
              <p>“{cit.quote}”</p>
              <cite className="text-xs text-[var(--ink-secondary)]">— {cit.title} [{cit.source_ref}]</cite>
            </blockquote>
          ))}
          {report.gaps.length > 0 && (
            <div className="mt-2 text-sm"><p className="font-medium">Research gaps</p>
              <ul className="list-disc pl-5">{report.gaps.map((g, i) => <li key={i}>{g}</li>)}</ul></div>)}
        </section>
      )}

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <section aria-label="Retrieved judgments" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Authorities</h2>
          <ul className="mt-2 grid gap-2">{judgments.map((j) => (
            <li key={j.id} className="text-sm">
              <Link className="font-medium underline" href={`/research/judgments/${j.id}`}>{j.case_title}</Link>
              <span className="text-[var(--ink-secondary)]"> · {j.court}</span>
              <div><Button onClick={() => save(j.id)}>Save to case</Button></div>
            </li>))}</ul>
          {judgments.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">Run a query to retrieve authorities.</p>}
        </section>
        <section aria-label="Report history" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Saved research</h2>
          <ul className="mt-2 grid gap-1 text-sm">{history.map((h) => (
            <li key={h.id}><button className="underline" onClick={() => openReport(h.id)}>{h.question.slice(0, 80)}</button></li>))}</ul>
          {history.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No research saved for this case yet.</p>}
        </section>
        <section aria-label="Saved authorities" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Saved authorities</h2>
          <ul className="mt-2 grid gap-1 text-sm">{saved.map((s) => <li key={s.id}>{s.authority_kind === "judgment" ? <Link className="underline" href={`/research/judgments/${s.authority_id}`}>{s.title}</Link> : <span>{s.title} <span className="text-[var(--ink-secondary)]">({s.authority_kind})</span></span>}</li>)}</ul>
          {saved.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">Nothing saved. Saved items stay external to case evidence.</p>}
          <h3 className="mt-3 font-medium">Citation Lab checks</h3>
          <ul className="mt-1 grid gap-1 text-sm">{labChecks.map((x) => (
            <li key={x.id}><Link className="underline" href={`/citations/${x.id}`}>{x.id.slice(0, 8)}… — {x.overall_status}</Link></li>))}</ul>
          {labChecks.length === 0 && <p className="mt-1 text-sm text-[var(--ink-secondary)]">No citation checks yet. <Link className="underline" href="/citations">Open Citation Lab</Link>.</p>}
        </section>
      </div>
    </Shell>
  );
}
