"use client";
/* Courtroom Arena landing inside a case: previous simulations, setup preview,
 * and start controls. All content is preparation aid, never a prediction. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls, labelCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem } from "@/lib/api";
import {
  ARENA_DISCLAIMER, SIM_TYPES, createSimulation, listCaseSimulations,
  simTypeLabel, startSimulation, type Simulation,
} from "@/lib/arena";

export default function ArenaLandingPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [sims, setSims] = useState<Simulation[]>([]);
  const [form, setForm] = useState({ sim_type: "full_case", title: "", position: "", issues: "" });
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [caseR, simR] = await Promise.all([
        api<{ case: CaseItem }>(`/cases/${id}`),
        listCaseSimulations(id),
      ]);
      setC(caseR.case); setSims(simR.simulations);
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
    finally { setLoading(false); }
  }, [id]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function create() {
    if (busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const issues = form.issues.split("\n").map((s) => s.trim()).filter(Boolean);
      const r = await createSimulation({
        case_id: id, sim_type: form.sim_type, title: form.title,
        config: { position: form.position, issues },
      });
      setMsg(`Simulation created (${r.simulation.status}). Open it to preview context, then start.`);
      setSims((p) => [r.simulation, ...p]);
      setForm({ sim_type: "full_case", title: "", position: "", issues: "" });
    } catch (e) { setErr(e instanceof Error ? e.message : "Create failed."); }
    setBusy(false);
  }

  async function start(simId: string) {
    setErr(""); setMsg("");
    try {
      const r = await startSimulation(simId);
      setMsg(`Simulation ${r.state}.`);
      load().catch(() => {});
    } catch (e) { setErr(e instanceof Error ? e.message : "Start failed."); }
  }

  return <Shell>
    <CaseNav id={id} current="arena" />
    <h1 className="mt-4 font-serif text-3xl">Courtroom Arena{c ? ` — ${c.title}` : ""}</h1>
    <p className="mt-1 text-sm font-medium">{ARENA_DISCLAIMER}</p>
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {msg && <p className="mt-3 text-sm">{msg}</p>}

    <section aria-label="Start new simulation" className="mt-6 rounded-[var(--radius-card)] border p-4">
      <h2 className="font-serif text-xl">Start new simulation</h2>
      <div className="mt-3 grid max-w-2xl gap-3">
        <label className={labelCls}>Simulation type
          <select className={inputCls} value={form.sim_type} onChange={(e) => setForm({ ...form, sim_type: e.target.value })}>
            {SIM_TYPES.map((t) => <option key={t} value={t}>{simTypeLabel(t)}</option>)}
          </select></label>
        <label className={labelCls}>Title<input className={inputCls} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Hearing prep — limitation" /></label>
        <label className={labelCls}>Your proposed position
          <textarea className={inputCls} rows={3} value={form.position} onChange={(e) => setForm({ ...form, position: e.target.value })} placeholder="The argument you want stress-tested…" /></label>
        <label className={labelCls}>Issues (one per line)
          <textarea className={inputCls} rows={2} value={form.issues} onChange={(e) => setForm({ ...form, issues: e.target.value })} placeholder="Limitation&#10;Delivery on 14 March 2024" /></label>
        <div><Button onClick={create} disabled={busy}>{busy ? "Creating…" : "Create simulation"}</Button></div>
      </div>
    </section>

    <section aria-label="Previous simulations" className="mt-6">
      <h2 className="font-serif text-xl">Previous simulations ({sims.length})</h2>
      {loading && <p className="mt-2 text-sm" aria-busy="true">Loading simulations…</p>}
      {!loading && sims.length === 0 && !err && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No simulations yet. Create one above.</p>}
      <ul className="mt-3 grid gap-2">{sims.map((s) => (
        <li key={s.id} className="rounded-[var(--radius-card)] border p-3 text-sm">
          <Link className="font-medium underline" href={`/cases/${id}/arena/${s.id}`}>{s.title || simTypeLabel(s.sim_type)}</Link>
          <span className="text-[var(--ink-secondary)]"> · {simTypeLabel(s.sim_type)} · {s.status}</span>
          {(s.status === "DRAFT" || s.status === "PAUSED" || s.status === "FAILED") && (
            <Button variant="secondary" onClick={() => start(s.id)}>Start</Button>)}
        </li>))}</ul>
    </section>
  </Shell>;
}
