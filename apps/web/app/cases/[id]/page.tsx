"use client";
/* Unified case overview: real persisted counts, workflow preparation
 * checklist (state, never a success prediction), parties, and activity. */
import Link from "next/link"; import { useParams, useRouter } from "next/navigation"; import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Check, Plus } from "lucide-react";
import { Button, buttonClassName } from "@nyaysahayak/ui"; import { Shell, inputCls, labelCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav"; import { api, type CaseItem, type Party } from "@/lib/api";

type PrepItem = { key: string; label: string; done: boolean; href: string };
type Overview = {
  case: CaseItem;
  counts: Record<string, number | string>;
  preparation: PrepItem[];
  activity: { id: string; action: string; created_at: string | null }[];
  disclaimer: string;
};

const COUNT_CARDS: [string, string][] = [
  ["documents", "Documents"], ["facts", "Facts"], ["claims", "Claims"],
  ["evidence_links", "Evidence links"], ["timeline_events", "Timeline events"],
  ["graph_nodes", "Graph nodes"], ["research_reports", "Research reports"],
  ["saved_authorities", "Saved authorities"], ["citation_checks", "Citation checks"],
  ["simulations", "Simulations"], ["reports", "Reports"],
];

export default function CaseDetailPage() {
  const { id } = useParams<{ id: string }>(); const [ov, setOv] = useState<Overview | null>(null);
  const [parties, setParties] = useState<Party[]>([]);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState(""); const [p, setP] = useState({ name: "", party_type: "petitioner", contact: "" }); const router = useRouter();
  const load = useCallback(() => {
    Promise.all([api<Overview>(`/cases/${id}/workspace/overview`), api<{ parties: Party[] }>(`/cases/${id}/parties`)])
      .then(([a, b]) => { setOv(a); setParties(b.parties); }).catch((x) => setErr(x.message));
  }, [id]);
  useEffect(load, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [busyAct, setBusyAct] = useState("");
  const [addingParty, setAddingParty] = useState(false);
  async function act(path: string, method = "POST", label: string, body?: object) { setErr(""); setBusyAct(label); try { await api(path, body ? { method, body: JSON.stringify(body) } : { method }); setMsg("Done."); load(); } catch (x) { setErr(x instanceof Error ? x.message : "Action failed."); } finally { setBusyAct(""); } }
  async function addParty(e: React.FormEvent) {
    e.preventDefault();
    if (addingParty || !p.name.trim()) return;
    setAddingParty(true);
    setMsg("");
    setErr("");
    try {
      await api(`/cases/${id}/parties`, { method: "POST", body: JSON.stringify({ ...p, name: p.name.trim() }) });
      setP({ name: "", party_type: "petitioner", contact: "" });
      setMsg("Party added.");
      load();
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not add party.");
    } finally {
      setAddingParty(false);
    }
  }
  if (err && !ov) return <Shell><p role="alert" className="text-sm text-[var(--status-contradicted)]">{err}</p><Link className="underline" href="/cases">Back to cases</Link></Shell>;
  if (!ov) return <Shell><p aria-busy="true" className="text-sm">Loading case…</p></Shell>;
  const c = ov.case;
  return <Shell>
    <CaseNav id={id} current="overview" />
    <header className="rounded-[var(--radius-feature)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-5 sm:p-7">
      <p className="text-sm font-medium text-[var(--accent-copper-ink)]">{c.case_number || "No case number"} · {c.case_type} · {c.status}</p>
      <h1 className="mt-2 break-words font-serif text-4xl sm:text-5xl">{c.title}</h1>
      {(c.court || c.jurisdiction) && <p className="mt-2 text-sm text-[var(--ink-secondary)]">{[c.court, c.jurisdiction].filter(Boolean).join(" · ")}</p>}
      {c.description && <p className="mt-4 max-w-3xl whitespace-pre-line text-sm leading-6">{c.description}</p>}
      <div className="mt-5 flex flex-wrap gap-2.5">
        <Link href={`/cases/${id}/edit`} className={buttonClassName("secondary")}>Edit case</Link>
        {c.status !== "archived"
          ? <Button variant="secondary" disabled={!!busyAct} onClick={() => act(`/cases/${id}/archive`, "POST", "archive")}>{busyAct === "archive" ? "Archiving…" : "Archive"}</Button>
          : <Button variant="secondary" disabled={!!busyAct} onClick={() => act(`/cases/${id}`, "PATCH", "unarchive", { status: "active" })}>{busyAct === "unarchive" ? "Restoring…" : "Un-archive"}</Button>}
        <Button variant="danger" disabled={!!busyAct} onClick={async () => { if (confirm("Delete this case? It will be soft-deleted per retention policy.")) { await act(`/cases/${id}`, "DELETE", "delete"); router.push("/cases"); } }}>Delete</Button>
      </div>
    </header>
    {msg && <p role="status" className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

    <section aria-label="Case intelligence counts" className="mt-8"><h2 className="font-semibold">Case intelligence</h2>
      <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-4">{COUNT_CARDS.map(([k, label]) => (
        <div key={k} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 sm:p-4"><p className="text-sm text-[var(--ink-secondary)]">{label}</p><p className="mt-1 font-serif text-3xl">{String(ov.counts[k] ?? "—")}</p></div>))}</div>
      <p className="mt-2 text-xs text-[var(--ink-secondary)]">Counts come from persisted records. Reviewed claims: {String(ov.counts.claims_reviewed ?? 0)} · reviewed evidence links: {String(ov.counts.evidence_links_reviewed ?? 0)} · open citation checks: {String(ov.counts.citations_open ?? 0)}.</p></section>

    <section aria-label="Preparation status" className="mt-8"><h2 className="font-semibold">Preparation status</h2>
      <p className="mt-1 text-xs text-[var(--ink-secondary)]">Workflow state only — not a prediction of any outcome.</p>
      <ul className="mt-3 grid gap-2 sm:grid-cols-2">{ov.preparation.map((s) => (
        <li key={s.key}>
          <Link href={`/cases/${id}${s.href}`} className="flex min-h-[3.25rem] items-center gap-3 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-3 py-2 text-sm font-medium hover:bg-[var(--surface-sunken)]">
            {s.done ? <Check aria-hidden="true" size={18} className="shrink-0 text-[var(--status-verified)]" /> : <span aria-hidden="true" className="size-[18px] shrink-0 rounded-full border-2 border-[var(--line-default)]" />}
            <span className="sr-only">{s.done ? "Complete" : "Pending"}. </span>
            <span className="flex-1">{s.label}</span>
            <ArrowRight aria-hidden="true" size={16} className="shrink-0 text-[var(--ink-secondary)]" />
          </Link>
        </li>))}</ul></section>

    <section className="mt-8 rounded-[var(--radius-feature)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-5 sm:p-6"><h2 className="font-semibold">Parties ({parties.length})</h2>
      {parties.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No parties yet. Add the petitioner and respondent to begin.</p>}
      <ul className="mt-3 grid gap-2">{parties.map((x) => <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm"><span><span className="font-medium">{x.name}</span> <span className="font-mono text-xs">{x.party_type}</span>{x.contact ? ` · ${x.contact}` : ""}</span><Button variant="ghost" onClick={async () => { await api(`/cases/${id}/parties/${x.id}`, { method: "DELETE" }).catch((e) => setErr(e.message)); load(); }}>Remove</Button></li>)}</ul>
      <form onSubmit={addParty} className="mt-5 grid max-w-2xl gap-4 border-t border-[var(--line-default)] pt-5" aria-busy={addingParty}>
        <label className={labelCls}>Party name<input className={inputCls} required value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className={labelCls}>Type<select className={inputCls} value={p.party_type} onChange={(e) => setP({ ...p, party_type: e.target.value })}>{["petitioner", "respondent", "intervenor", "other"].map((t) => <option key={t}>{t}</option>)}</select></label>
          <label className={labelCls}>Contact (optional)<input className={inputCls} value={p.contact} onChange={(e) => setP({ ...p, contact: e.target.value })} /></label>
        </div>
        <Button type="submit" className="sm:justify-self-start" disabled={addingParty}><Plus aria-hidden="true" size={18} />{addingParty ? "Adding…" : "Add party"}</Button>
      </form>
    </section>
    <p className="mt-8 text-xs text-[var(--ink-secondary)]">{ov.disclaimer}</p>
    <section id="activity" className="mt-8"><h2 className="font-semibold">Activity</h2>{ov.activity.length === 0 ? <p className="mt-2 text-sm text-[var(--ink-secondary)]">No activity recorded yet.</p> : <ul className="mt-3 grid gap-1 text-sm">{ov.activity.map((a) => <li key={a.id} className="flex justify-between border-b border-[var(--line-default)] py-2"><span className="font-mono text-xs">{a.action}</span><span className="text-xs text-[var(--ink-secondary)]">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}</span></li>)}</ul>}</section>
  </Shell>;
}
