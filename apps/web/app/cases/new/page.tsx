"use client";
import Link from "next/link"; import { useRouter } from "next/navigation"; import { useEffect, useState } from "react";
import { Button, buttonClassName } from "@nyaysahayak/ui"; import { Shell, inputCls, labelCls } from "@/components/shell"; import { api, type Org } from "@/lib/api";
export default function NewCasePage() {
  const [orgs, setOrgs] = useState<Org[] | null>(null); const [f, setF] = useState({ organization_id: "", title: "", case_number: "", case_type: "civil", jurisdiction: "", court: "", description: "" }); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const router = useRouter();
  useEffect(() => { api<{ organizations: Org[] }>("/organizations").then((r) => { setOrgs(r.organizations); if (r.organizations[0]) setF((s) => ({ ...s, organization_id: r.organizations[0]!.id })); }).catch((x) => { setOrgs([]); setErr(x.message); }); }, []);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((s) => ({ ...s, [k]: e.target.value }));
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); setErr(""); try { const r = await api<{ case: { id: string } }>("/cases", { method: "POST", body: JSON.stringify(f) }); router.push(`/cases/${r.case.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Could not create case."); } finally { setBusy(false); } }
  return <Shell><h1 className="font-serif text-4xl">New case</h1>
    {orgs === null && <p className="mt-4 text-sm" aria-busy="true">Loading organizations…</p>}
    {orgs !== null && err && <p role="alert" className="mt-6 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {orgs !== null && !err && orgs.length === 0 && <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">Create an organization first</p><p className="text-sm text-[var(--ink-secondary)]">Cases belong to an organization for access control.</p><Link href="/organization" className={buttonClassName() + " mt-3"}>Go to organization</Link></div>}
    {orgs !== null && !err && orgs.length > 0 && <form onSubmit={submit} className="mt-6 grid max-w-2xl gap-4">
      <label className={labelCls}>Organization<select className={inputCls} value={f.organization_id} onChange={set("organization_id")}>{orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
      <label className={labelCls}>Title<input className={inputCls} required value={f.title} onChange={set("title")} placeholder="e.g. Sharma v. State of NCT" /></label>
      <div className="grid gap-4 sm:grid-cols-2"><label className={labelCls}>Case number<input className={inputCls} value={f.case_number} onChange={set("case_number")} /></label>
      <label className={labelCls}>Type<select className={inputCls} value={f.case_type} onChange={set("case_type")}>{["civil", "criminal", "writ", "arbitration", "other"].map((t) => <option key={t}>{t}</option>)}</select></label></div>
      <div className="grid gap-4 sm:grid-cols-2"><label className={labelCls}>Jurisdiction<input className={inputCls} value={f.jurisdiction} onChange={set("jurisdiction")} /></label>
      <label className={labelCls}>Court<input className={inputCls} value={f.court} onChange={set("court")} /></label></div>
      <label className={labelCls}>Description<textarea className={inputCls} rows={4} value={f.description} onChange={set("description")} /></label>
      <div className="flex gap-3"><Button type="submit" disabled={busy}>{busy ? "Creating…" : "Create case"}</Button><Link href="/cases" className={buttonClassName("secondary")}>Cancel</Link></div></form>}
  </Shell>;
}
