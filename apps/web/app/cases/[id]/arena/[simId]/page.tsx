"use client";
/* Courtroom Arena session: agent exchanges, interactive turns, findings,
 * sources, and the final preparation report. Partial failures stay visible;
 * unavailable agents are never faked. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls, labelCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import {
  ARENA_DISCLAIMER, REPORT_SECTIONS, agentRuns, arenaSourceHref, endSimulation,
  getReport, listFindings, listMessages, listSources, pauseSimulation,
  postMessage, requestReview, resumeSimulation, roleLabel, simulationStatus,
  startSimulation, type AgentState, type ArenaSource,
} from "@/lib/arena";

type Run = { id: string; role: string; status: string; output: Record<string, unknown>; error: string; engine: string };

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section aria-label={title} className="mt-6 rounded-[var(--radius-card)] border p-4">
    <h2 className="font-serif text-xl">{title}</h2><div className="mt-2">{children}</div></section>;
}

function StrList({ items }: { items: unknown }) {
  const arr = Array.isArray(items) ? items : [];
  if (arr.length === 0) return <p className="text-sm text-[var(--ink-secondary)]">None recorded.</p>;
  return <ul className="grid gap-1 text-sm">{arr.map((x, i) => (
    <li key={i} className="border-l-2 pl-2">{typeof x === "string" ? x : JSON.stringify(x)}</li>))}</ul>;
}

export default function ArenaSessionPage() {
  const { id, simId } = useParams<{ id: string; simId: string }>();
  const [status, setStatus] = useState(""); const [agents, setAgents] = useState<Record<string, AgentState>>({});
  const [runs, setRuns] = useState<Run[]>([]);
  const [messages, setMessages] = useState<{ id: string; role: string; text: string }[]>([]);
  const [findings, setFindings] = useState<{ findings: { id: string; agent_role: string; title: string; detail: string; hypothetical: boolean; verification_status: string }[]; split: Record<string, number> } | null>(null);
  const [sources, setSources] = useState<ArenaSource[]>([]);
  const [report, setReport] = useState<{ version: number; sections: Record<string, unknown> } | null>(null);
  const [target, setTarget] = useState("bench_judge");
  const [text, setText] = useState(""); const [reviewPrompt, setReviewPrompt] = useState("");
  const [err, setErr] = useState(""); const [msg, setMsg] = useState(""); const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [st, rn, ms] = await Promise.all([
        simulationStatus(simId), agentRuns(simId), listMessages(simId)]);
      setStatus(st.status); setAgents(st.agents);
      setRuns(rn.runs as Run[]); setMessages(ms.messages);
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
  }, [simId]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function act(fn: () => Promise<unknown>, done: string, refreshFindings = false) {
    setErr(""); setMsg(""); setBusy(true);
    try {
      await fn(); setMsg(done); await load();
      if (refreshFindings) await loadFindings();
    }
    catch (e) { setErr(e instanceof Error ? e.message : "Action failed."); }
    setBusy(false);
  }

  async function loadFindings() {
    setErr("");
    try {
      const [f, s] = await Promise.all([listFindings(simId), listSources(simId)]);
      setFindings(f); setSources(s.sources);
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
  }

  // Findings and sources are cheap lists — load once with the session so the
  // section is never silently stale. The preparation report stays manual.
  useEffect(() => { loadFindings().catch(() => {}); }, [simId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function loadReport() {
    setErr("");
    try { setReport(await getReport(simId)); }
    catch (e) { setErr(e instanceof Error ? e.message : "No report yet — end the simulation first."); }
  }

  return <Shell>
    <CaseNav id={id} current="arena" />
    <h1 className="mt-4 font-serif text-3xl">Arena session</h1>
    <p className="mt-1 text-sm font-medium">{ARENA_DISCLAIMER}</p>
    <p className="mt-1 text-sm">Status: <span className="font-medium">{status || "loading…"}</span></p>
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {msg && <p className="mt-3 text-sm">{msg}</p>}

    <div className="mt-4 flex flex-wrap gap-2">
      <Button variant="secondary" disabled={busy} onClick={() => act(() => startSimulation(simId), "Started.", true)}>Start / resume pipeline</Button>
      <Button variant="secondary" disabled={busy} onClick={() => act(() => pauseSimulation(simId), "Paused.", true)}>Pause</Button>
      <Button variant="secondary" disabled={busy} onClick={() => act(() => resumeSimulation(simId), "Resumed.", true)}>Resume</Button>
      <Button variant="secondary" disabled={busy} onClick={() => act(() => endSimulation(simId).then(() => loadReport()).then(() => loadFindings()), "Ended; report generated.")}>End + report</Button>
      <Button variant="secondary" disabled={busy} onClick={() => act(async () => { await load(); await loadFindings(); }, "Refreshed.")}>Refresh</Button>
    </div>

    <Section title="Agent progress">
      {Object.keys(agents).length === 0 && <p className="text-sm text-[var(--ink-secondary)]">No agent runs yet.</p>}
      <ul className="grid gap-2">{Object.entries(agents).map(([role, a]) => (
        <li key={role} className="text-sm">
          <span className="font-medium">{roleLabel(role)}</span>
          <span className="text-[var(--ink-secondary)]"> · {a.status} · engine {a.engine || "—"}</span>
          {(a.status === "FAILED" || a.status === "TIMED_OUT") && (
            <span className="block text-xs text-[var(--status-contradicted)]">Unavailable{a.error ? `: ${a.error}` : " — other agents are unaffected."}</span>)}
        </li>))}</ul>
    </Section>

    <Section title="Agent outputs">
      {runs.length === 0 && <p className="text-sm text-[var(--ink-secondary)]">Start the pipeline to produce agent analysis.</p>}
      {runs.map((r) => (
        <details key={r.id} className="mt-2 rounded border p-2 text-sm">
          <summary className="cursor-pointer font-medium">{roleLabel(r.role)} — {r.status} ({r.engine || "no engine"})</summary>
          <p className="mt-1">{String((r.output as Record<string, unknown>).summary ?? "No summary.")}</p>
        </details>))}
    </Section>

    <Section title="Talk to an agent">
      <div className="grid max-w-2xl gap-2">
        <label className={labelCls}>Agent
          <select className={inputCls} value={target} onChange={(e) => setTarget(e.target.value)}>
            {["opposing_counsel", "bench_judge", "redteam_critic", "courtroom_coach"].map((r) => (
              <option key={r} value={r}>{roleLabel(r)}</option>))}
          </select></label>
        <label className={labelCls}>Message
          <textarea className={inputCls} rows={2} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Ask the Bench Judge a question, or answer one…" /></label>
        <div><Button disabled={busy || !text.trim()} onClick={() => act(() => postMessage(simId, target, text.trim()).then(() => setText("")), "Sent.")}>Send</Button></div>
        <label className={labelCls}>Request focused review
          <input className={inputCls} value={reviewPrompt} onChange={(e) => setReviewPrompt(e.target.value)} placeholder="Summarize strengths." /></label>
        <div><Button variant="secondary" disabled={busy || !reviewPrompt.trim()} onClick={() => act(() => requestReview(simId, target, reviewPrompt.trim()), "Review requested.")}>Request review</Button></div>
      </div>
      <ul className="mt-3 grid max-w-3xl gap-1 text-sm">{messages.map((m) => (
        <li key={m.id} className="border-l-2 pl-2"><span className="font-medium">{roleLabel(m.role)}:</span> {m.text}</li>))}</ul>
    </Section>

    <Section title="Findings and sources">
      <div><Button variant="secondary" onClick={loadFindings}>Load findings + sources</Button></div>
      {findings && <p className="mt-2 text-sm">Grounded: {findings.split.source_grounded} · Hypothetical: {findings.split.hypothetical} · Needs review: {findings.split.needs_review}</p>}
      {findings && <ul className="mt-2 grid gap-1 text-sm">{findings.findings.map((f) => (
        <li key={f.id} className="border-l-2 pl-2">
          <span className="font-medium">{f.title}</span>
          <span className="text-[var(--ink-secondary)]"> · {roleLabel(f.agent_role)}{f.hypothetical ? " · hypothetical" : ""} · {f.verification_status}</span>
          <span className="block text-xs">{f.detail}</span></li>))}</ul>}
      {sources.length > 0 && <ul className="mt-2 grid gap-1 text-sm">{sources.map((s, i) => {
        const href = arenaSourceHref(id, s);
        return (
          <li key={i}>{s.available ? "● " : "○ "}{href ? <Link className="underline" href={href}>{s.label || s.kind}</Link> : <span>{s.label || s.kind} (unlinked — see locator)</span>}<span className="text-xs text-[var(--ink-secondary)]"> {s.locator}</span></li>);
      })}</ul>}
    </Section>

    <Section title="Preparation report">
      <div><Button variant="secondary" onClick={loadReport}>Load latest report</Button></div>
      {report && <p className="mt-2 text-sm">Version {report.version}</p>}
      {report && REPORT_SECTIONS.filter((s) => s in report.sections).map((s) => (
        <details key={s} className="mt-2 rounded border p-2 text-sm">
          <summary className="cursor-pointer font-medium">{s.replace(/_/g, " ")}</summary>
          <div className="mt-1"><StrList items={(report.sections as Record<string, unknown>)[s]} /></div>
        </details>))}
    </Section>
  </Shell>;
}
