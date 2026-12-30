"use client";
import Link from "next/link"; import { useEffect, useState } from "react";
import { buttonClassName, StatusBadge } from "@nyaysahayak/ui"; import { Shell, inputCls } from "@/components/shell"; import { api, type CaseItem } from "@/lib/api";
export default function CasesPage() {
  const [q, setQ] = useState(""); const [type, setType] = useState(""); const [status, setStatus] = useState(""); const [rows, setRows] = useState<CaseItem[] | null>(null); const [err, setErr] = useState("");
  useEffect(() => { const t = setTimeout(() => { const p = new URLSearchParams({ q, case_type: type, status }); api<{ cases: CaseItem[] }>(`/cases?${p}`).then((r) => setRows(r.cases)).catch((x) => setErr(x.message)); }, 250); return () => clearTimeout(t); }, [q, type, status]);
  return <Shell>
    <div className="flex flex-wrap items-center justify-between gap-3"><h1 className="font-serif text-4xl">Cases</h1><Link href="/cases/new" className={buttonClassName()}>New case</Link></div>
    <div className="mt-5 flex flex-wrap gap-3">
      <input aria-label="Search cases" placeholder="Search title or case number…" className={`${inputCls} max-w-xs`} value={q} onChange={(e) => setQ(e.target.value)} />
      <select aria-label="Case type" className={inputCls.replace("w-full", "w-auto")} value={type} onChange={(e) => setType(e.target.value)}><option value="">All types</option>{["civil", "criminal", "writ", "arbitration", "other"].map((t) => <option key={t} value={t}>{t}</option>)}</select>
      <select aria-label="Status" className={inputCls.replace("w-full", "w-auto")} value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="active">active</option><option value="archived">archived</option></select>
    </div>
    {err && <p role="alert" className="mt-4 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {rows === null && !err && <p className="mt-6 text-sm" aria-busy="true">Loading cases…</p>}
    {rows && rows.length === 0 && <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">No cases match</p><p className="text-sm text-[var(--ink-secondary)]">Try a different search, or create a new case.</p></div>}
    {rows && rows.length > 0 && <div className="mt-5 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]"><table className="w-full min-w-[640px] text-left text-sm"><thead className="bg-[var(--surface-sunken)]"><tr><th className="p-3">Case</th><th className="p-3">Number</th><th className="p-3">Type</th><th className="p-3">Status</th><th className="p-3">Court</th></tr></thead><tbody>{rows.map((c) => <tr key={c.id} className="border-t border-[var(--line-default)]"><td className="p-3"><Link className="font-medium underline" href={`/cases/${c.id}`}>{c.title}</Link></td><td className="p-3 font-mono text-xs">{c.case_number || "—"}</td><td className="p-3">{c.case_type}</td><td className="p-3"><StatusBadge status={c.status === "archived" ? "missing" : "fact"} /> <span className="ml-1">{c.status}</span></td><td className="p-3">{c.court || "—"}</td></tr>)}</tbody></table></div>}
  </Shell>;
}
