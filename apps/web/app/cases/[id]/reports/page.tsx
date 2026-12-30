"use client";
/* Case preparation reports: create threads, configure sections, preview the
 * outline, generate PDF/DOCX, download versioned artifacts. Workflow states
 * only — no readiness scores, ever. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button, buttonClassName } from "@nyaysahayak/ui";
import { Shell, inputCls, labelCls } from "@/components/shell";
import { CaseNav } from "@/components/case-nav";
import { api } from "@/lib/api";
import {
  REPORT_DISCLAIMER, REPORT_TYPES, cancelReport, createReport,
  defaultConfig, downloadHref, generateReport, getReportThread,
  getVersion, isTerminal, previewReport, reportTypeLabel,
  versionStatusTone, type ReportConfig, type ReportThread, type ReportVersion,
} from "@/lib/reports";

const ALL_SECTIONS: [string, string][] = [
  ["case_overview", "Case overview"], ["parties", "Parties and representation"],
  ["case_background", "Case background"], ["document_inventory", "Document inventory"],
  ["executive_summary", "Executive summary"], ["extracted_facts", "Extracted facts"],
  ["claims", "Claims and counterclaims"], ["issues", "Issues for consideration"],
  ["evidence_inventory", "Evidence inventory"], ["claim_evidence_mapping", "Claim-to-evidence mapping"],
  ["contradictions", "Potential contradictions"], ["timeline", "Case timeline"],
  ["graph_summary", "Master Case Graph summary"], ["statutes", "Relevant statutes"],
  ["judgments", "Relevant judgments"], ["research_findings", "Legal research findings"],
  ["citation_verification", "Citation verification report"], ["arena_findings", "Courtroom Arena findings"],
  ["evidence_gaps", "Evidence gaps"], ["unresolved_questions", "Unresolved questions"],
  ["further_preparation", "Further preparation recommendations"], ["source_index", "Source index"],
  ["limitations", "Limitations and disclaimers"],
];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section aria-label={title} className="mt-6 rounded-[var(--radius-card)] border p-4">
    <h2 className="font-serif text-xl">{title}</h2><div className="mt-2">{children}</div></section>;
}

export default function ReportsPage() {
  const { id } = useParams<{ id: string }>();
  const [threads, setThreads] = useState<ReportThread[]>([]);
  const [openId, setOpenId] = useState("");
  const [versions, setVersions] = useState<ReportVersion[]>([]);
  const [form, setForm] = useState({ report_type: "full_preparation", title: "" });
  const [cfg, setCfg] = useState<ReportConfig>(defaultConfig("full_preparation", ALL_SECTIONS.map(([k]) => k)));
  const [outline, setOutline] = useState<{ sections: { key: string; label: string; items: number }[]; warnings: string[]; excluded_unreviewed: boolean; include_unreviewed: boolean; fingerprint: string } | null>(null);
  const [verDetail, setVerDetail] = useState<{ warnings: string[]; excluded_unreviewed: boolean } | null>(null);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState(""); const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api<{ reports: ReportThread[] }>(`/cases/${id}/reports`);
      setThreads(r.reports);
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
    finally { setLoading(false); }
  }, [id]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  async function open(threadId: string) {
    setErr(""); setOpenId(threadId); setVerDetail(null); setOutline(null);
    try {
      const r = await getReportThread(id, threadId);
      setVersions(r.versions);
      const latest = r.versions.find((v) => v.status === "COMPLETED") ?? r.versions[0];
      if (latest?.config) {
        setCfg({ ...defaultConfig(r.report.report_type, []), ...(latest.config as unknown as ReportConfig) });
      } else {
        setCfg(defaultConfig(r.report.report_type, ALL_SECTIONS.map(([k]) => k)));
      }
    } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); }
  }

  async function create() {
    if (busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await createReport(id, form.report_type, form.title);
      setMsg(`Report thread created (${reportTypeLabel(r.report.report_type)}). Configure sections, preview, then generate.`);
      setOpenId(r.report.id); setVersions([]); setOutline(null);
      load().catch(() => {});
    } catch (e) { setErr(e instanceof Error ? e.message : "Create failed."); }
    setBusy(false);
  }

  async function preview() {
    if (!openId) { setErr("Select or create a report thread first."); return; }
    setErr(""); setMsg("");
    try {
      const r = await previewReport(id, openId, cfg);
      setOutline(r.outline);
      if (r.snapshot_warnings.length) setMsg(`Snapshot warnings: ${r.snapshot_warnings.join(" ")}`);
    } catch (e) { setErr(e instanceof Error ? e.message : "Preview failed."); }
  }

  async function generate() {
    if (!openId || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await generateReport(id, openId, cfg);
      setMsg(r.state === "reused" ? `Reused version ${r.version_number} (identical config, unchanged sources).` : `Generation ${r.state} — version ${r.version_number}.`);
      open(r.report.id).catch(() => {});
      load().catch(() => {});
    } catch (e) { setErr(e instanceof Error ? e.message : "Generation failed."); }
    setBusy(false);
  }

  function toggleSection(key: string) {
    setCfg((c) => ({ ...c, sections: c.sections.includes(key) ? c.sections.filter((s) => s !== key) : [...c.sections, key] }));
  }

  return <Shell>
    <CaseNav id={id} current="reports" />
    <h1 className="mt-4 font-serif text-3xl">Preparation reports</h1>
    <p className="mt-1 text-sm text-[var(--ink-secondary)]">{REPORT_DISCLAIMER}</p>
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    {msg && <p className="mt-3 text-sm">{msg}</p>}

    <Section title="New report thread">
      <div className="grid max-w-2xl gap-3">
        <label className={labelCls}>Report type
          <select className={inputCls} value={form.report_type} onChange={(e) => setForm({ ...form, report_type: e.target.value })}>
            {REPORT_TYPES.map((t) => <option key={t} value={t}>{reportTypeLabel(t)}</option>)}
          </select></label>
        <label className={labelCls}>Title<input className={inputCls} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Hearing preparation — March" /></label>
        <div><Button onClick={create} disabled={busy}>{busy ? "Creating…" : "Create thread"}</Button></div>
      </div>
    </Section>

    <Section title={`Report threads (${threads.length})`}>
      {loading && <p className="text-sm" aria-busy="true">Loading report threads…</p>}
      {!loading && threads.length === 0 && !err && <p className="text-sm text-[var(--ink-secondary)]">No report threads yet.</p>}
      <ul className="grid gap-2">{threads.map((t) => (
        <li key={t.id} className="rounded-[var(--radius-card)] border p-3 text-sm">
          <button className="font-medium underline" onClick={() => open(t.id)}>{t.title || reportTypeLabel(t.report_type)}</button>
          <span className="text-[var(--ink-secondary)]"> · {reportTypeLabel(t.report_type)} · {t.status}{t.latest_version_number ? ` · v${t.latest_version_number}` : ""}{t.stale ? " · STALE — sources changed" : ""}</span>
          {t.error_message && <span className="block text-xs text-[var(--status-contradicted)]">{t.error_message}</span>}
        </li>))}</ul>
    </Section>

    {openId && (
      <>
        <Section title="Configure sections and sources">
          <fieldset><legend className="text-sm font-medium">Sections</legend>
            <div className="mt-2 grid gap-1 sm:grid-cols-2">{ALL_SECTIONS.map(([k, label]) => (
              <label key={k} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={cfg.sections.includes(k)} onChange={() => toggleSection(k)} />{label}
              </label>))}</div></fieldset>
          <div className="mt-3 grid max-w-2xl gap-3 sm:grid-cols-2">
            <label className={labelCls}>Source detail
              <select className={inputCls} value={cfg.source_detail} onChange={(e) => setCfg({ ...cfg, source_detail: e.target.value })}>
                <option value="compact">Compact</option><option value="standard">Standard</option><option value="full">Full</option>
              </select></label>
            <label className={labelCls}>Timeline from<input className={inputCls} value={cfg.timeline_from} onChange={(e) => setCfg({ ...cfg, timeline_from: e.target.value })} placeholder="2024-01-01" /></label>
            <label className={labelCls}>Timeline to<input className={inputCls} value={cfg.timeline_to} onChange={(e) => setCfg({ ...cfg, timeline_to: e.target.value })} placeholder="2024-12-31" /></label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={cfg.include_unreviewed} onChange={(e) => setCfg({ ...cfg, include_unreviewed: e.target.checked })} />Include unreviewed material (labelled)</label>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={preview}>Preview outline</Button>
            <Button onClick={generate} disabled={busy}>{busy ? "Working…" : "Generate PDF + DOCX"}</Button>
          </div>
          {outline && (
            <div className="mt-3 text-sm">
              <p className="font-medium">Outline — {outline.sections.length} sections · fingerprint {outline.fingerprint.slice(0, 12)}…{outline.excluded_unreviewed ? " · unreviewed material excluded" : ""}</p>
              <ul className="mt-1 grid gap-1">{outline.sections.map((s) => <li key={s.key}>{s.label} — {s.items} item(s)</li>)}</ul>
              {outline.warnings.map((w, i) => <p key={i} className="mt-1 text-xs text-[var(--accent-copper-ink)]">Warning: {w}</p>)}
            </div>)}
        </Section>

        <Section title={`Versions (${versions.length})`}>
          {versions.length === 0 && <p className="text-sm text-[var(--ink-secondary)]">No generations yet.</p>}
          <ul className="grid gap-2">{versions.map((v) => (
            <li key={v.id} className="rounded-[var(--radius-card)] border p-3 text-sm">
              <span className="font-medium">v{v.version_number}</span>
              <span className="text-[var(--ink-secondary)]"> · {v.status} ({versionStatusTone(v.status)}){v.pdf_pages ? ` · ${v.pdf_pages} PDF pages` : ""}</span>
              {v.error_message && <span className="block text-xs text-[var(--status-contradicted)]">{v.error_message}</span>}
              <span className="mt-2 flex flex-wrap gap-2">
                {v.status === "COMPLETED" && (
                  <>
                    <a className={buttonClassName("secondary")} href={downloadHref(id, openId, "pdf", v.version_number)}>Download PDF</a>
                    <a className={buttonClassName("secondary")} href={downloadHref(id, openId, "docx", v.version_number)}>Download DOCX</a>
                    <Button variant="ghost" onClick={async () => { try { const d = await getVersion(id, openId, v.version_number); setVerDetail({ warnings: d.version.warnings, excluded_unreviewed: d.version.excluded_unreviewed }); } catch (e) { setErr(e instanceof Error ? e.message : "Load failed."); } }}>Inspect</Button>
                  </>)}
                {!isTerminal(v.status) && <Button variant="ghost" onClick={async () => { try { await cancelReport(id, openId); open(openId).catch(() => {}); } catch (e) { setErr(e instanceof Error ? e.message : "Cancel failed."); } }}>Cancel</Button>}
              </span>
            </li>))}</ul>
          {verDetail && (
            <div className="mt-2 text-sm">
              <p>Unreviewed material excluded: {verDetail.excluded_unreviewed ? "yes" : "no"}</p>
              {verDetail.warnings.map((w, i) => <p key={i} className="text-xs">Warning: {w}</p>)}
            </div>)}
          <p className="mt-2 text-xs text-[var(--ink-secondary)]">Historical versions never change; regenerating after new case activity creates a new version and marks older views stale.</p>
        </Section>
      </>
    )}
    <p className="mt-6 text-xs text-[var(--ink-secondary)]"><Link className="underline" href={`/cases/${id}`}>Back to case overview</Link></p>
  </Shell>;
}
