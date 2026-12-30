"use client";
import Link from "next/link"; import { useEffect, useState } from "react";
import { buttonClassName } from "@nyaysahayak/ui"; import { Shell } from "@/components/shell"; import { api, type CaseItem, type Org } from "@/lib/api";
export default function DashboardPage() {
  const [cases, setCases] = useState<CaseItem[] | null>(null); const [orgs, setOrgs] = useState<Org[]>([]); const [err, setErr] = useState("");
  useEffect(() => { Promise.allSettled([api<{ cases: CaseItem[] }>("/cases"), api<{ organizations: Org[] }>("/organizations")]).then(([c, o]) => { if (c.status === "fulfilled") setCases(c.value.cases); else setErr(c.reason?.message ?? "Could not load cases."); if (o.status === "fulfilled") setOrgs(o.value.organizations); else if (c.status === "fulfilled") setErr((e) => e ? e : (o.reason?.message ?? "Could not load organizations.")); }); }, []);
  return <Shell>
    <h1 className="font-serif text-4xl">Dashboard</h1>
    {err && <p role="alert" className="mt-4 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {cases === null && !err && <p className="mt-6 text-sm" aria-busy="true">Loading cases…</p>}
    {cases && <div className="mt-6 grid gap-4 sm:grid-cols-3">
      <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Active cases</p><p className="mt-2 font-serif text-4xl">{cases.filter((c) => c.status === "active").length}</p></div>
      <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Archived</p><p className="mt-2 font-serif text-4xl">{cases.filter((c) => c.status === "archived").length}</p></div>
      <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4"><p className="text-xs uppercase tracking-widest">Organizations</p><p className="mt-2 font-serif text-4xl">{orgs.length}</p></div>
    </div>}
    {cases && cases.length === 0 && <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">No cases yet</p><p className="mt-1 text-sm text-[var(--ink-secondary)]">{orgs.length === 0 ? "Create an organization first, then open your first case." : "Open your first case to begin. Upload documents, then extract intelligence."}</p><div className="mt-4 flex gap-3">{orgs.length === 0 ? <Link href="/organization" className={buttonClassName()}>Create organization</Link> : <Link href="/cases/new" className={buttonClassName()}>Create case</Link>}</div></div>}
    {cases && cases.length > 0 && <section className="mt-8"><h2 className="font-semibold">Recent cases</h2><ul className="mt-3 grid gap-2">{cases.slice(0, 5).map((c) => <li key={c.id} className="flex justify-between rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm"><Link className="font-medium underline" href={`/cases/${c.id}`}>{c.title}</Link><span className="font-mono text-xs">{c.case_number || c.case_type} · {c.status}</span></li>)}</ul></section>}
  </Shell>;
}
