"use client";
/* Persisted research report: original query, case context, sources,
 * passages, citations, statutory versions, timestamp, verification. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Shell } from "@/components/shell";
import { DISCLAIMER, getReport, type ResearchReport } from "@/lib/research";

export default function ReportPage() {
  const { rid } = useParams<{ rid: string }>();
  const [r, setR] = useState<ResearchReport | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    getReport(rid).then((x) => setR(x.report)).catch((e) => setErr(e instanceof Error ? e.message : "Load failed."));
  }, [rid]);
  if (err) return <Shell><p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p></Shell>;
  if (!r) return <Shell><p className="text-sm" aria-busy="true">Loading report…</p></Shell>;
  return (
    <Shell>
      <p className="text-sm"><Link className="underline" href="/research">← Back to research</Link></p>
      <h1 className="mt-1 font-serif text-2xl">{r.question}</h1>
      <p className="mt-1 text-xs text-[var(--ink-secondary)]">
        {r.research_timestamp ?? ""} · Engine {r.engine} · {r.citations.length} citation(s)
      </p>
      <section aria-label="Synthesis" className="mt-4 rounded-[var(--radius-card)] border p-4">
        <p className="text-sm">{r.synthesis}</p>
        {r.citations.map((c, i) => (
          <blockquote key={i} className="mt-2 border-l-2 pl-3 text-sm">
            <p>“{c.quote}”</p>
            <cite className="text-xs text-[var(--ink-secondary)]">— {c.title} [{c.source_ref}]</cite>
          </blockquote>
        ))}
      </section>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section aria-label="Limitations" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Limitations</h2>
          <ul className="mt-2 list-disc pl-5 text-sm">{r.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </section>
        <section aria-label="Gaps" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Unresolved questions</h2>
          <ul className="mt-2 list-disc pl-5 text-sm">{r.gaps.map((g, i) => <li key={i}>{g}</li>)}</ul>
          {r.gaps.length === 0 && <p className="text-sm text-[var(--ink-secondary)]">None recorded.</p>}
        </section>
      </div>
      <p className="mt-6 text-xs text-[var(--ink-secondary)]">{DISCLAIMER}</p>
    </Shell>
  );
}
