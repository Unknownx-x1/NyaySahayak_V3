"use client";
import Link from "next/link"; import { useParams, useRouter } from "next/navigation"; import { useEffect, useState } from "react";
import { Button, buttonClassName } from "@nyaysahayak/ui"; import { Shell, inputCls, labelCls } from "@/components/shell"; import { api, type CaseItem } from "@/lib/api";
export default function EditCasePage() {
  const { id } = useParams<{ id: string }>(); const [f, setF] = useState<CaseItem | null>(null); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const router = useRouter();
  useEffect(() => { api<{ case: CaseItem }>(`/cases/${id}`).then((r) => setF(r.case)).catch((x) => setErr(x.message)); }, [id]);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((s) => (s ? { ...s, [k]: e.target.value } : s));
  async function submit(e: React.FormEvent) { e.preventDefault(); if (!f) return; setBusy(true); setErr(""); try { await api(`/cases/${id}`, { method: "PATCH", body: JSON.stringify({ title: f.title, case_number: f.case_number, case_type: f.case_type, jurisdiction: f.jurisdiction, court: f.court, description: f.description }) }); router.push(`/cases/${id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Save failed."); } finally { setBusy(false); } }
  if (!f) return <Shell>{err ? <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p> : <p aria-busy="true" className="text-sm">Loading case…</p>}</Shell>;
  return <Shell><h1 className="font-serif text-4xl">Edit case</h1><form onSubmit={submit} className="mt-6 grid max-w-2xl gap-4">
    {err && <p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p>}
    <label className={labelCls}>Title<input className={inputCls} required value={f.title} onChange={set("title")} /></label>
    <div className="grid gap-4 sm:grid-cols-2"><label className={labelCls}>Case number<input className={inputCls} value={f.case_number} onChange={set("case_number")} /></label><label className={labelCls}>Type<select className={inputCls} value={f.case_type} onChange={set("case_type")}>{["civil", "criminal", "writ", "arbitration", "other"].map((t) => <option key={t}>{t}</option>)}</select></label></div>
    <div className="grid gap-4 sm:grid-cols-2"><label className={labelCls}>Jurisdiction<input className={inputCls} value={f.jurisdiction} onChange={set("jurisdiction")} /></label><label className={labelCls}>Court<input className={inputCls} value={f.court} onChange={set("court")} /></label></div>
    <label className={labelCls}>Description<textarea className={inputCls} rows={4} value={f.description} onChange={set("description")} /></label>
    <div className="flex gap-3"><Button type="submit" disabled={busy}>{busy ? "Saving…" : "Save changes"}</Button><Link href={`/cases/${id}`} className={buttonClassName("secondary")}>Cancel</Link></div></form></Shell>;
}
