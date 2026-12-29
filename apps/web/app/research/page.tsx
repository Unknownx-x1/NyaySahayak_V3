"use client";
/* Global Legal Research workspace: statutes, judgments, grounded answers.
 * Every authority shown comes from the server corpus; fixtures are labelled
 * and never presented as live law. */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell";
import {
  DISCLAIMER, listJudgments, listProvisions, listReports, listSources,
  listStatutes, runQuery, transitions,
  type JudgmentCard, type LegalSource, type Provision, type ResearchReport, type Statute,
} from "@/lib/research";

function FixtureBadge({ on }: { on: boolean }) {
  if (!on) return null;
  return <span className="ml-2 rounded-full border border-[var(--accent-copper-ink)] px-2 py-0.5 text-xs">Fixture — not a legal authority</span>;
}

export default function ResearchHome() {
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [statutes, setStatutes] = useState<Statute[]>([]);
  const [provisions, setProvisions] = useState<Provision[]>([]);
  const [judgments, setJudgments] = useState<JudgmentCard[]>([]);
  const [sources, setSources] = useState<LegalSource[]>([]);
  const [recent, setRecent] = useState<{ id: string; question: string }[]>([]);
  const [trans, setTrans] = useState<{ from: string; to: string }[]>([]);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [s, st, t] = await Promise.all([listSources(), listStatutes({}), transitions()]);
      setSources(s.sources); setStatutes(st.statutes.slice(0, 6));
      setTrans(t.pairs);
      await listReports().then((r) => setRecent(r.reports.map((x) => ({ id: x.id, question: x.question })))).catch(() => {});
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function search() {
    if (!q.trim() || busy) return;
    setErr(""); setBusy(true); setReport(null);
    try {
      if (kind === "statute") {
        setStatutes((await listStatutes({ q: q.trim() })).statutes);
        setProvisions([]); setJudgments([]);
      } else if (kind === "provision") {
        setProvisions((await listProvisions({ q: q.trim() })).provisions);
        setStatutes([]); setJudgments([]);
      } else if (kind === "judgment") {
        setJudgments((await listJudgments({ q: q.trim() })).judgments);
        setStatutes([]); setProvisions([]);
      } else {
        const [st, pr, ju] = await Promise.all([
          listStatutes({ q: q.trim() }), listProvisions({ q: q.trim() }), listJudgments({ q: q.trim() })]);
        setStatutes(st.statutes); setProvisions(pr.provisions); setJudgments(ju.judgments);
      }
      const r = await runQuery({ question: q.trim() }).catch((e) => { setErr(e instanceof Error ? e.message : "The grounded answer failed; corpus results below are unaffected."); return null; });
      if (r) { setReport(r.report); setRecent((p) => [{ id: r.report.id, question: q.trim() }, ...p].slice(0, 8)); }
    } catch (e) { setErr(e instanceof Error ? e.message : "Search failed."); }
    setBusy(false);
  }

  return (
    <Shell>
      <h1 className="font-serif text-3xl">Legal Research</h1>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">{DISCLAIMER}</p>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
        <input aria-label="Research search" className={inputCls} value={q}
          onChange={(e) => setQ(e.target.value)} placeholder="Statute, provision, citation, case name, or legal question…"
          onKeyDown={(e) => { if (e.key === "Enter") search(); }} />
        <select aria-label="Search scope" className={inputCls + " sm:w-40"} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="all">All</option><option value="statute">Statutes</option>
          <option value="provision">Provisions</option><option value="judgment">Judgments</option>
        </select>
        <Button onClick={search} disabled={busy}>{busy ? "Searching…" : "Search"}</Button>
      </div>
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
      {loading && !err && <p className="mt-3 text-sm" aria-busy="true">Loading sources and statutes…</p>}

      {report && (
        <section aria-label="Research answer" className="mt-6 rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-xl">Grounded answer</h2>
          <p className="mt-2 text-sm">{report.synthesis}</p>
          {report.citations.map((c, i) => (
            <blockquote key={i} className="mt-2 border-l-2 pl-3 text-sm">
              <p>“{c.quote}”</p>
              <cite className="text-xs text-[var(--ink-secondary)]">— {c.title} [{c.source_ref}]</cite>
            </blockquote>
          ))}
          {report.gaps.length > 0 && (
            <div className="mt-2 text-sm"><p className="font-medium">Research gaps</p>
              <ul className="list-disc pl-5">{report.gaps.map((g, i) => <li key={i}>{g}</li>)}</ul></div>)}
          <p className="mt-2 text-xs text-[var(--ink-secondary)]">Engine: {report.engine} · {report.citations.length} citation(s)</p>
        </section>
      )}

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <section aria-label="Statutes" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Statutes</h2>
          <ul className="mt-2 grid gap-2">{statutes.map((s) => (
            <li key={s.id} className="text-sm"><span className="font-medium">{s.title}</span>
              <span className="text-[var(--ink-secondary)]"> · {s.act_number}{s.year ? ` · ${s.year}` : ""} · {s.status}</span>
              <FixtureBadge on={s.is_fixture} /></li>))}</ul>
          {statutes.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No statutes for this query.</p>}
        </section>
        <section aria-label="Judgments" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Judgments</h2>
          <ul className="mt-2 grid gap-2">{judgments.map((j) => (
            <li key={j.id} className="text-sm">
              <Link className="underline" href={`/research/judgments/${j.id}`}>{j.case_title}</Link>
              <span className="text-[var(--ink-secondary)]"> · {j.court} · {j.judgment_date ?? "date unknown"}</span>
              {j.matched_on && <span className="block text-xs text-[var(--ink-secondary)]">Why matched: {j.matched_on.join("; ")}</span>}
              <FixtureBadge on={j.is_fixture} /></li>))}</ul>
          {judgments.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No judgments for this query.</p>}
        </section>
        <section aria-label="Provisions" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Provisions</h2>
          <ul className="mt-2 grid gap-2">{provisions.map((p) => (
            <li key={p.id} className="text-sm"><span className="font-medium">{p.statute_short || p.statute_title} s.{p.section_number}</span>
              <span className="text-[var(--ink-secondary)]"> — {p.heading}</span>
              <FixtureBadge on={p.is_fixture} /></li>))}</ul>
          {provisions.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No provisions for this query.</p>}
        </section>
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <section aria-label="Sources" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Sources</h2>
          <ul className="mt-2 grid gap-1 text-sm">{sources.map((s) => (
            <li key={s.source_key}>{s.official ? "● " : "○ "}{s.name}
              <span className="text-[var(--ink-secondary)]"> · {s.health}{s.enabled ? "" : " · disabled"}</span></li>))}</ul>
        </section>
        <section aria-label="Criminal law transition" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Criminal law transition</h2>
          <ul className="mt-2 grid gap-1 text-sm">{trans.map((t) => (
            <li key={t.from}>{t.from} → {t.to}</li>))}</ul>
          <p className="mt-2 text-xs text-[var(--ink-secondary)]">Sections are never auto-mapped; verify the authoritative concordance.</p>
        </section>
        <section aria-label="Recent research" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Recent research</h2>
          <ul className="mt-2 grid gap-1 text-sm">{recent.map((r) => (
            <li key={r.id}><Link className="underline" href={`/research/reports/${r.id}`}>{r.question.slice(0, 80)}</Link></li>))}</ul>
          {recent.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No saved research yet.</p>}
        </section>
      </div>
    </Shell>
  );
}
