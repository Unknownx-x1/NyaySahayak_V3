"use client";
/* Judgment viewer: metadata, source link, paragraph navigation, in-text
 * search, highlighted relevant passages, extracted issues, provisions,
 * cited authorities, related judgments. */
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Shell, inputCls } from "@/components/shell";
import { DISCLAIMER, judgmentDetail } from "@/lib/research";

type Detail = Awaited<ReturnType<typeof judgmentDetail>>;

export default function JudgmentPage() {
  const { jid } = useParams<{ jid: string }>();
  const [d, setD] = useState<Detail | null>(null);
  const [q, setQ] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    judgmentDetail(jid).then(setD).catch((e) => setErr(e instanceof Error ? e.message : "Load failed."));
  }, [jid]);
  if (err) return <Shell><p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p></Shell>;
  if (!d) return <Shell><p className="text-sm" aria-busy="true">Loading judgment…</p></Shell>;
  const j = d.judgment;
  const ql = q.trim().toLowerCase();
  const paras = (d.paragraphs as { id: string; para_number: string | null; para_text: string }[])
    .filter((p) => !ql || p.para_text.toLowerCase().includes(ql));
  const analysis = d.analysis as { issues?: { text: string }[]; holding?: { text: string }[]; disclaimer?: string };
  return (
    <Shell>
      <p className="text-sm"><Link className="underline" href="/research">← Back to research</Link></p>
      <h1 className="mt-1 font-serif text-3xl">{j.case_title}</h1>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">
        {j.court} · {j.judgment_date ?? "date unknown"}
        {j.neutral_citation ? ` · ${j.neutral_citation}` : ""}
        {j.reported_citation ? ` · ${j.reported_citation}` : ""}
      </p>
      {j.case_number && <p className="text-sm text-[var(--ink-secondary)]">{j.case_number}{j.bench ? ` · ${j.bench}` : ""}</p>}
      {j.is_fixture && <p className="mt-2 text-sm font-medium">Fixture — not a legal authority.</p>}
      {j.source_url && <p className="mt-1 text-sm"><a className="underline" href={j.source_url} target="_blank" rel="noreferrer">Original source</a></p>}
      <p className="mt-1 text-xs text-[var(--ink-secondary)]">
        Verification: {j.verification_status}{j.statutes_cited.length > 0 ? ` · Provisions: ${j.statutes_cited.join(", ")}` : ""}
      </p>
      <div className="mt-4 max-w-md">
        <input aria-label="Search within judgment" className={inputCls} value={q}
          onChange={(e) => setQ(e.target.value)} placeholder="Search within judgment…" />
      </div>
      <section aria-label="Paragraphs" className="mt-4 grid gap-3">
        {paras.map((p) => (
          <article key={p.id} id={`para-${p.id}`} className="rounded-[var(--radius-card)] border p-3">
            <h2 className="text-sm font-medium">Para {p.para_number ?? "(unnumbered)"}</h2>
            <p className="mt-1 text-sm">{p.para_text}</p>
          </article>
        ))}
        {paras.length === 0 && <p className="text-sm text-[var(--ink-secondary)]">{ql ? "No paragraphs match this search." : "No paragraph text recorded for this judgment — metadata and analysis above are still available."}</p>}
      </section>
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <section aria-label="Extracted issues" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Issues & holding</h2>
          <ul className="mt-2 grid gap-1 text-sm">
            {(analysis.issues ?? []).map((x, i) => <li key={i}>{x.text}</li>)}
            {(analysis.holding ?? []).map((x, i) => <li key={`h${i}`}><strong>Holding:</strong> {x.text}</li>)}
          </ul>
          {analysis.disclaimer && <p className="mt-2 text-xs text-[var(--ink-secondary)]">{analysis.disclaimer}</p>}
        </section>
        <section aria-label="Cited and related" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Cited authorities & related</h2>
          <ul className="mt-2 grid gap-1 text-sm">
            {(d.citations_out as { to: string; relationship: string; verification_status: string }[]).map((e, i) => (
              <li key={i}>{e.to} — {e.relationship} ({e.verification_status})</li>))}
            {(d.cited_by as { from: string; relationship: string }[]).map((e, i) => (
              <li key={`b${i}`}>Cited by {e.from} — {e.relationship}</li>))}
          </ul>
          {(d.citations_out as unknown[]).length === 0 && (d.cited_by as unknown[]).length === 0 &&
            <p className="mt-2 text-sm text-[var(--ink-secondary)]">No precedent edges recorded.</p>}
        </section>
      </div>
      <p className="mt-6 text-xs text-[var(--ink-secondary)]">{DISCLAIMER}</p>
    </Shell>
  );
}
