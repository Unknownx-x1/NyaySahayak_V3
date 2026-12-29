"use client";
import { useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell, inputCls, labelCls } from "@/components/shell"; import { api, type Org } from "@/lib/api";
type Member = { id: string; email: string; name: string; role: string };
export default function OrganizationPage() {
  const [orgs, setOrgs] = useState<Org[] | null>(null); const [sel, setSel] = useState(""); const [members, setMembers] = useState<Member[]>([]); const [name, setName] = useState(""); const [invite, setInvite] = useState({ email: "", role: "member" }); const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  function loadOrgs() { return api<{ organizations: Org[] }>("/organizations").then((r) => { setOrgs(r.organizations); if (!sel && r.organizations[0]) setSel(r.organizations[0].id); }); }
  useEffect(() => { loadOrgs().catch((x) => setErr(x.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (sel) api<{ members: Member[] }>(`/organizations/${sel}/members`).then((r) => setMembers(r.members)).catch((x) => setErr(x.message)); }, [sel]);
  async function create(e: React.FormEvent) { e.preventDefault(); setErr(""); try { await api("/organizations", { method: "POST", body: JSON.stringify({ name }) }); setName(""); setMsg("Organization created."); await loadOrgs(); } catch (x) { setErr(x instanceof Error ? x.message : "Failed."); } }
  async function addMember(e: React.FormEvent) { e.preventDefault(); setErr(""); try { await api(`/organizations/${sel}/members`, { method: "POST", body: JSON.stringify(invite) }); setMsg("Member added."); const r = await api<{ members: Member[] }>(`/organizations/${sel}/members`); setMembers(r.members); } catch (x) { setErr(x instanceof Error ? x.message : "Failed."); } }
  return <Shell><h1 className="font-serif text-4xl">Organization</h1>
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}{msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {orgs === null && <p className="mt-4 text-sm" aria-busy="true">Loading organizations…</p>}
    {orgs && orgs.length === 0 && <p className="mt-4 text-sm text-[var(--ink-secondary)]">No organization yet. Create one to open cases.</p>}
    <form onSubmit={create} className="mt-6 grid max-w-md gap-3"><label className={labelCls}>New organization name<input className={inputCls} required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Rao Chambers" /></label><Button type="submit">Create organization</Button></form>
    {orgs && orgs.length > 0 && <section className="mt-8"><label className={labelCls}>Current organization<select className={`${inputCls} max-w-md`} value={sel} onChange={(e) => setSel(e.target.value)}>{orgs.map((o) => <option key={o.id} value={o.id}>{o.name} ({o.role})</option>)}</select></label>
    <h2 className="mt-6 font-semibold">Members ({members.length})</h2><ul className="mt-2 grid gap-1 text-sm">{members.map((m) => <li key={m.id} className="flex justify-between border-b border-[var(--line-default)] py-2"><span>{m.name} · {m.email}</span><span className="font-mono text-xs">{m.role}</span></li>)}</ul>
    <form onSubmit={addMember} className="mt-4 grid max-w-md gap-3"><label className={labelCls}>Invite by email (user must already have an account)<input className={inputCls} type="email" required value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></label><label className={labelCls}>Role<select className={inputCls} value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })}>{["admin", "member", "viewer"].map((r) => <option key={r}>{r}</option>)}</select></label><Button type="submit" variant="secondary" disabled={!sel}>{sel ? "Add member" : "Select an organization first"}</Button></form></section>}
  </Shell>;
}
