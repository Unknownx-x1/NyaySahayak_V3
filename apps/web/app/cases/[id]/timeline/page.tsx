"use client";
/* Case timeline: chronological reconstruction over extracted events.
 * Occurrence dates are display-only copies; document dates stay separate.
 * Conflicts are review flags — neither date is ever selected as correct. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem } from "@/lib/api";
import { reviewMeta } from "@/lib/intelligence";
import { docHref } from "@/lib/graph";
import {
  bucketLabel,
  correctTimelineDate,
  dateStatusMeta,
  getTimelineEntry,
  getTimelineOverview,
  listTimelineConflicts,
  listTimelineEvents,
  listTimelineVersions,
  precisionLabel,
  regenerateTimeline,
  reviewTimelineConflict,
  reviewTimelineEntry,
  sortEntries,
  type TimelineConflict,
  type TimelineEntry,
  type TimelineOverview,
  type TimelineVersion,
} from "@/lib/timeline";

function Tone({ tone, label }: { tone: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium">
      <span aria-hidden="true" style={{ color: tone }}>●</span>{label}
    </span>
  );
}

export default function TimelinePage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [ov, setOv] = useState<TimelineOverview | null>(null);
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState<TimelineVersion[]>([]);
  const [events, setEvents] = useState<TimelineEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [conflicts, setConflicts] = useState<TimelineConflict[]>([]);
  const [totalConflicts, setTotalConflicts] = useState(0);
  const [view, setView] = useState<"timeline" | "list">("timeline");
  const [selId, setSelId] = useState("");
  const [detail, setDetail] = useState<{ entry: TimelineEntry; related_claims: { id: string; title: string }[]; related_evidence: { id: string; label: string }[]; conflicts: TimelineConflict[] } | null>(null);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [entity, setEntity] = useState("");
  const [docId, setDocId] = useState("");
  const [reviewFilter, setReviewFilter] = useState("");
  const [dateStatus, setDateStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [hideUndated, setHideUndated] = useState(false);
  const [hideApprox, setHideApprox] = useState(false);
  const [conflictsOnly, setConflictsOnly] = useState(false);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [correcting, setCorrecting] = useState(false);
  const [dateForm, setDateForm] = useState({ date_as_written: "", normalized_date: "", date_precision: "exact", note: "" });
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    const [caseR, ovR, versR] = await Promise.all([
      api<{ case: CaseItem }>(`/cases/${id}`),
      getTimelineOverview(id),
      listTimelineVersions(id).catch(() => ({ versions: [] as TimelineVersion[], total: 0 })),
    ]);
    setC(caseR.case);
    setOv(ovR);
    setVersions(versR.versions);
    if (!versionId && ovR.version) setVersionId(ovR.version.id);
    return ovR;
  }, [id, versionId]);

  const [evPage, setEvPage] = useState(1);
  const [showAllConf, setShowAllConf] = useState(false);
  const PER = 50;
  const loadAll = useCallback(async (vid: string | undefined, f: Record<string, string | boolean>, pg = evPage) => {
    const params: Record<string, string> = { page: String(pg) };
    if (vid) params.version_id = vid;
    for (const [k, v] of Object.entries(f)) {
      if (typeof v === "string" && v) params[k] = v;
    }
    if (f.hideUndated) params.include_undated = "false";
    if (f.conflictsOnly) params.conflicts_only = "true";
    params.sort = sortDir;
    const [er, cr] = await Promise.all([
      listTimelineEvents(id, params),
      listTimelineConflicts(id, vid ? { version_id: vid } : {}),
    ]);
    if (!vid) setVersionId(er.version.id);
    let list = er.events;
    if (f.hideApprox) list = list.filter((e) => e.date_status === "EXACT" || e.date_status === "UNDATED");
    setEvents(sortEntries(list, sortDir));
    setTotal(er.total);
    setConflicts(cr.conflicts);
    setTotalConflicts(cr.total);
    setSelId("");
    setDetail(null);
    setCorrecting(false);
  }, [id, sortDir, evPage]);

  useEffect(() => {
    setLoading(true);
    loadOverview()
      .then((o) => (o.version ? loadAll(o.version.id, {}) : null))
      .catch((x) => setErr(x.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  function currentFilters(): Record<string, string | boolean> {
    return {
      q, event_category: category, entity, document_id: docId, review_status: reviewFilter,
      date_status: dateStatus, date_from: dateFrom, date_to: dateTo,
      hideUndated, hideApprox, conflictsOnly,
    };
  }

  async function goPage(p: number) {
    setEvPage(p); setErr("");
    try { await loadAll(versionId || undefined, currentFilters(), p); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not load the timeline."); }
  }

  async function applyFilters(e?: React.FormEvent) {
    e?.preventDefault();
    setErr("");
    setMsg("");
    setEvPage(1);
    try {
      await loadAll(versionId || undefined, currentFilters(), 1);
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load the timeline.");
    }
  }

  async function resetFilters() {
    setQ(""); setCategory(""); setEntity(""); setDocId(""); setReviewFilter("");
    setDateStatus(""); setDateFrom(""); setDateTo("");
    setHideUndated(false); setHideApprox(false); setConflictsOnly(false);
    setEvPage(1);
    setErr(""); setMsg("");
    try {
      await loadAll(versionId || undefined, {}, 1);
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load the timeline.");
    }
  }

  async function regenerate() {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const r = await regenerateTimeline(id, "manual regeneration from workspace");
      if (r.reused) {
        setMsg("Timeline is already current — no changes since the last snapshot.");
      } else if (r.queued) {
        setMsg("Regeneration queued on the worker. Refreshing…");
        let settled = false;
        for (let i = 0; i < 20; i++) {
          await new Promise((s) => setTimeout(s, 3000));
          const o = await getTimelineOverview(id);
          if (o.version && o.version.id !== versionId && o.version.status === "CURRENT") { settled = true; break; }
        }
        if (!settled) setMsg("Regeneration is still running on the worker. Wait a minute, then press Apply to fetch the new snapshot.");
      } else if (r.version) {
        setMsg(`Timeline rebuilt: ${r.version.event_count} events, ${r.version.conflict_count} potential conflicts.`);
      }
      const o = await loadOverview();
      if (o.version) await loadAll(o.version.id, currentFilters());
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Regeneration failed; the last valid snapshot is preserved.");
    } finally {
      setBusy(false);
    }
  }

  async function switchVersion(vid: string) {
    setVersionId(vid);
    setErr("");
    try {
      await loadAll(vid, currentFilters());
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load that snapshot.");
    }
  }

  async function select(entryId: string) {
    setSelId(entryId);
    setCorrecting(false);
    setErr("");
    try {
      const d = await getTimelineEntry(id, entryId);
      setDetail(d);
      setDateForm({
        date_as_written: d.entry.date_as_written,
        normalized_date: d.entry.normalized_date ?? "",
        date_precision: d.entry.date_precision,
        note: "",
      });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load event details.");
    }
  }

  async function review(action: "accept" | "reject" | "needs_clarification") {
    if (!detail) return;
    setErr("");
    try {
      const r = await reviewTimelineEntry(id, detail.entry.id, action);
      setDetail({ ...detail, entry: r.entry });
      setEvents((prev) => prev.map((e) => (e.id === r.entry.id ? r.entry : e)));
      setMsg("Review recorded. The decision survives regeneration.");
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Review failed.");
    }
  }

  async function submitDateCorrection(e: React.FormEvent) {
    e.preventDefault();
    if (!detail) return;
    setErr("");
    setMsg("");
    try {
      const r = await correctTimelineDate(id, detail.entry.id, dateForm);
      setDetail({ ...detail, entry: r.entry });
      setEvents((prev) => prev.map((ev) => (ev.id === r.entry.id ? r.entry : ev)));
      setCorrecting(false);
      setMsg("Date correction saved. The original extraction is untouched; the correction survives regeneration.");
      const o = await loadOverview();
      if (o.version) await loadAll(o.version.id, currentFilters());
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Date correction failed.");
    }
  }

  async function reviewConflict(cid: string, action: "accept" | "reject") {
    setErr("");
    try {
      const r = await reviewTimelineConflict(id, cid, action);
      setConflicts((prev) => prev.map((cf) => (cf.id === cid ? r.conflict : cf)));
      if (detail) {
        setDetail({ ...detail, conflicts: detail.conflicts.map((cf) => (cf.id === cid ? r.conflict : cf)) });
      }
      setMsg("Conflict review recorded.");
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Conflict review failed.");
    }
  }

  const version = ov?.version ?? null;
  const isStale = !!ov?.stale;
  const selected = useMemo(() => events.find((e) => e.id === selId) ?? detail?.entry ?? null, [events, selId, detail]);

  return (
    <Shell>
      <CaseNav id={id} current="timeline" />

      <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl">Case Timeline</h1>
          {c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {versions.length > 1 && (
            <label className="flex items-center gap-1 text-[var(--ink-secondary)]">Snapshot
              <select aria-label="Timeline snapshot" className={inputCls.replace("w-full", "w-auto")} value={versionId} onChange={(e) => switchVersion(e.target.value)}>
                {versions.map((v) => <option key={v.id} value={v.id}>v{v.version_number} · {v.status}</option>)}
              </select>
            </label>
          )}
          <Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate timeline"}</Button>
        </div>
      </div>

      {version && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs" role="status">
          <Tone tone={isStale ? "var(--status-disputed)" : "var(--status-verified)"} label={isStale ? "Stale" : version.status === "CURRENT" ? "Current" : version.status} />
          <span className="font-mono">v{version.version_number}</span>
          <span className="text-[var(--ink-secondary)]">
            {version.event_count} events · {version.conflict_count} potential conflicts · {version.undated_count} undated
            {version.created_at ? ` · generated ${new Date(version.created_at).toLocaleString()}` : ""}
          </span>
        </div>
      )}

      {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

      {loading && <p className="mt-6 text-sm" aria-busy="true">Loading timeline…</p>}

      {!loading && !version && (
        <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-6">
          <p className="font-medium">No timeline yet</p>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">Extract intelligence from the case documents first, then generate the timeline. Every event keeps its source passage.</p>
          <div className="mt-4"><Button onClick={regenerate} disabled={busy}>{busy ? "Generating…" : "Generate timeline"}</Button></div>
        </div>
      )}

      {!loading && version && version.status === "FAILED" && (
        <p role="alert" className="mt-4 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-sm text-[var(--status-contradicted)]">
          The latest generation failed{version.error_message ? `: ${version.error_message}` : "."} The last valid snapshot is preserved — pick an earlier snapshot above or regenerate.
        </p>
      )}

      {!loading && version && version.status !== "FAILED" && (
        <>
          {isStale && (
            <div className="mt-4 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-sm" role="note">
              <p><span className="font-medium" style={{ color: "var(--status-disputed)" }}>This timeline is stale.</span> Source documents or intelligence changed since it was generated.</p>
              <div className="mt-2"><Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate now"}</Button></div>
            </div>
          )}

          <dl className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ["Events", String(version.event_count), "Exact, approximate, uncertain and undated"],
              ["Potential conflicts", String(totalConflicts), "Same event, different dates — human review"],
              ["Undated", String(version.undated_count), "Listed, never discarded"],
              ["Exact dates", String(ov?.date_status_counts.EXACT ?? 0), "Day-precision occurrences"],
            ].map(([k, v, hint]) => (
              <div key={k} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3">
                <dt className="text-xs uppercase tracking-widest text-[var(--ink-secondary)]">{k}</dt>
                <dd className="mt-1 font-serif text-2xl">{v}</dd>
                <dd className="mt-1 text-xs text-[var(--ink-secondary)]">{hint}</dd>
              </div>
            ))}
          </dl>

          <div className="mt-4 flex gap-2 text-sm" role="tablist" aria-label="Timeline view">
            {(["timeline", "list"] as const).map((v) => (
              <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}
                className={`rounded-[var(--radius-control)] border px-3 py-1.5 ${view === v ? "border-[var(--accent-primary)] bg-[var(--surface-sunken)] font-medium text-[var(--accent-primary)]" : "border-[var(--line-default)] bg-[var(--surface-raised)] hover:bg-[var(--surface-sunken)]"}`}>
                {v === "timeline" ? "Chronological view" : "List view"}
              </button>
            ))}
          </div>

          <form onSubmit={applyFilters} className="mt-4 grid gap-2 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm md:grid-cols-4">
            <label className="grid gap-1 font-medium">Search events
              <input aria-label="Search events" className={inputCls} placeholder="Delivery, payment, filing…" value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
            <label className="grid gap-1 font-medium">Category
              <select className={inputCls} value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">All categories</option>
                {Object.keys(ov?.category_counts ?? {}).sort().map((ct) => <option key={ct} value={ct}>{ct}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">Person / entity
              <input aria-label="Filter by person or entity" className={inputCls} placeholder="Name…" value={entity} onChange={(e) => setEntity(e.target.value)} />
            </label>
            <label className="grid gap-1 font-medium">Source document
              <select className={inputCls} value={docId} onChange={(e) => setDocId(e.target.value)}>
                <option value="">All documents</option>
                {(ov?.documents ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">Date status
              <select className={inputCls} value={dateStatus} onChange={(e) => setDateStatus(e.target.value)}>
                <option value="">Exact + approximate + uncertain + undated</option>
                {["EXACT", "APPROXIMATE", "UNCERTAIN", "UNDATED"].map((s) => <option key={s} value={s}>{dateStatusMeta(s).label}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">From (YYYY[-MM[-DD]])
              <input className={inputCls} placeholder="2023" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            </label>
            <label className="grid gap-1 font-medium">To (YYYY[-MM[-DD]])
              <input className={inputCls} placeholder="2024-12" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            </label>
            <label className="grid gap-1 font-medium">Review
              <select className={inputCls} value={reviewFilter} onChange={(e) => setReviewFilter(e.target.value)}>
                <option value="">All</option>
                {["PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION"].map((s) => <option key={s} value={s}>{reviewMeta(s).label}</option>)}
              </select>
            </label>
            <fieldset className="grid content-end gap-1 text-[13px]">
              <legend className="sr-only">Display options</legend>
              <label className="flex items-center gap-2"><input type="checkbox" checked={hideUndated} onChange={(e) => setHideUndated(e.target.checked)} /> Hide undated</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={hideApprox} onChange={(e) => setHideApprox(e.target.checked)} /> Hide approximate dates</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={conflictsOnly} onChange={(e) => setConflictsOnly(e.target.checked)} /> Conflicts only</label>
            </fieldset>
            <div className="flex items-end gap-2">
              <Button type="submit" variant="secondary">Apply</Button>
              <Button variant="ghost" onClick={resetFilters}>Reset</Button>
              <label className="ml-auto flex items-center gap-1 text-xs text-[var(--ink-secondary)]">Order
                <select aria-label="Sort order" className={inputCls.replace("w-full", "w-auto")} value={sortDir} onChange={(e) => setSortDir(e.target.value as "asc" | "desc")}>
                  <option value="asc">Oldest first</option>
                  <option value="desc">Newest first</option>
                </select>
              </label>
            </div>
          </form>

          <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_340px]">
            <section aria-label={view === "timeline" ? "Chronological timeline" : "Timeline list"}>
              {view === "timeline" ? (
                <TimelineList events={events} total={total} caseId={id} selId={selId} onSelect={select} />
              ) : (
                <TimelineTable events={events} total={total} caseId={id} selId={selId} onSelect={select} />
              )}
              {total > PER && <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={evPage <= 1} onClick={() => goPage(evPage - 1)}>Previous</Button><span>Page {evPage} of {Math.ceil(total / PER)} ({total} total)</span><Button variant="secondary" disabled={evPage >= Math.ceil(total / PER)} onClick={() => goPage(evPage + 1)}>Next</Button></div>}
              {conflicts.length > 0 && (
                <section aria-label="Potential date conflicts" className="mt-6">
                  <h2 className="font-semibold">Potential date conflicts <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">{totalConflicts}</span></h2>
                  <ul className="mt-2 grid gap-2">
                    {conflicts.slice(0, showAllConf ? conflicts.length : 5).map((cf) => (
                      <li key={cf.id} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm">
                        <p className="text-xs font-medium uppercase tracking-widest" style={{ color: "var(--status-contradicted)" }}>Potential conflict — requires human review</p>
                        {cf.statements.map((s, i) => (
                          <p key={i} className="mt-1.5 text-[13px]">“{(s.quote || "").slice(0, 200)}” <span className="font-mono text-xs text-[var(--ink-secondary)]">({s.date_as_written || "undated"} · {s.document_name || "document"} p.{s.page_number ?? "—"})</span></p>
                        ))}
                        <p className="mt-1 text-xs text-[var(--ink-secondary)]">{cf.reason}</p>
                        <div className="mt-2 flex items-center gap-2 text-xs">
                          <span>{reviewMeta(cf.review_status).label}</span>
                          {(cf.review_status === "PENDING_REVIEW" || cf.review_status === "NEEDS_CLARIFICATION") && (
                            <>
                              <Button variant="secondary" onClick={() => reviewConflict(cf.id, "accept")}>Accept</Button>
                              <Button variant="ghost" onClick={() => reviewConflict(cf.id, "reject")}>Reject</Button>
                            </>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                  {conflicts.length > 5 && <button className="mt-2 text-xs underline" onClick={() => setShowAllConf((s) => !s)}>{showAllConf ? "Show fewer" : `Show all ${conflicts.length}`}</button>}
                </section>
              )}
            </section>

            <TimelineDetail
              entry={selected}
              detail={detail}
              caseId={id}
              correcting={correcting}
              dateForm={dateForm}
              setDateForm={setDateForm}
              onClose={() => { setSelId(""); setDetail(null); setCorrecting(false); }}
              onReview={review}
              onStartCorrect={() => setCorrecting(true)}
              onSubmitCorrect={submitDateCorrection}
              onSelect={(eid) => select(eid)}
            />
          </div>
          <p className="mt-6 text-xs text-[var(--ink-secondary)]">Occurrence dates come from the documents; document dates are shown separately and never order the timeline. A missing date keeps the event listed — absence of a date is not absence of the event.</p>
        </>
      )}
    </Shell>
  );
}

function EventDate({ e }: { e: TimelineEntry }) {
  const m = dateStatusMeta(e.date_status);
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      <span aria-hidden="true" style={{ color: m.tone }}>●</span>
      {e.date_as_written || m.label}
      <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">
        {precisionLabel(e.date_precision)}{e.normalized_date ? ` · ${e.normalized_date}` : ""}
      </span>
    </span>
  );
}

function TimelineList({ events, total, caseId, selId, onSelect }: {
  events: TimelineEntry[]; total: number; caseId: string;
  selId: string; onSelect: (eid: string) => void;
}) {
  let lastBucket = "";
  return (
    <div>
      <h2 className="font-semibold">Chronology <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">{events.length === total ? `${total} events in view` : `${events.length} of ${total} events in view (filters hide the rest)`}</span></h2>
      <ol className="mt-3 grid gap-0 border-l-2 border-[var(--line-default)] pl-0">
        {events.map((e) => {
          const bucket = bucketLabel(e);
          const showBucket = bucket !== lastBucket;
          lastBucket = bucket;
          const href = docHref(caseId, e.document_id, e.page_number);
          return (
            <li key={e.id} className="relative pl-5 pb-4">
              <span aria-hidden="true" className="absolute -left-[7px] top-1.5 h-3 w-3 rounded-full border-2 border-[var(--surface-base)]" style={{ background: dateStatusMeta(e.date_status).tone }} />
              {showBucket && <p className="font-mono text-xs uppercase tracking-widest text-[var(--ink-secondary)]">{bucket}</p>}
              <button className={`mt-1 block w-full rounded-[var(--radius-card)] border p-3 text-left ${selId === e.id ? "border-[var(--accent-primary)] bg-[var(--surface-sunken)]" : "border-[var(--line-default)] bg-[var(--surface-raised)] hover:bg-[var(--surface-sunken)]"}`} onClick={() => onSelect(e.id)}>
                <EventDate e={e} />
                <p className="mt-1 text-sm leading-6">{e.description}</p>
                <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-[var(--ink-secondary)]">
                  <span className="font-mono">{e.event_category}</span>
                  {e.conflict_group_id && <span style={{ color: "var(--status-contradicted)" }}>date conflict — review</span>}
                  {e.entities.slice(0, 3).map((n) => <span key={n}>{n}</span>)}
                  <span>{reviewMeta(e.review_status).label}</span>
                </p>
              </button>
              {href && <p className="mt-1 text-xs"><Link className="underline" href={href}>{e.document_name || "document"} · p.{e.page_number ?? "—"}</Link></p>}
            </li>
          );
        })}
      </ol>
      {events.length === 0 && <p className="mt-2 text-sm text-[var(--ink-secondary)]">No events match these filters. Reset to see the full chronology, including undated events.</p>}
    </div>
  );
}

function TimelineTable({ events, total, caseId, selId, onSelect }: {
  events: TimelineEntry[]; total: number; caseId: string;
  selId: string; onSelect: (eid: string) => void;
}) {
  return (
    <>
      <h2 className="font-semibold">Events <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">{total} total</span></h2>
      <div className="mt-2 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="bg-[var(--surface-sunken)]"><tr>
            <th className="p-2 font-medium">Date</th><th className="p-2 font-medium">Status</th>
            <th className="p-2 font-medium">Event</th><th className="p-2 font-medium">Category</th>
            <th className="p-2 font-medium">Source</th>
          </tr></thead>
          <tbody>
            {events.map((e) => {
              const href = docHref(caseId, e.document_id, e.page_number);
              return (
                <tr key={e.id} className={`border-t border-[var(--line-default)] align-top ${selId === e.id ? "bg-[var(--surface-sunken)]" : ""}`}>
                  <td className="max-w-[220px] p-2"><button className="text-left font-medium underline" onClick={() => onSelect(e.id)}>{e.date_as_written || "—"}</button>
                    <span className="ml-2 font-mono text-xs text-[var(--ink-secondary)]">{e.normalized_date ?? ""}</span></td>
                  <td className="p-2"><Tone tone={dateStatusMeta(e.date_status).tone} label={dateStatusMeta(e.date_status).label} /></td>
                  <td className="max-w-[300px] p-2">{e.description.slice(0, 160)}{e.conflict_group_id ? " ⚠" : ""}</td>
                  <td className="p-2 font-mono text-xs">{e.event_category}</td>
                  <td className="p-2 text-xs">{href ? <Link className="underline" href={href}>{e.document_name || "document"} · p.{e.page_number ?? "—"}</Link> : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function TimelineDetail({ entry, detail, caseId, correcting, dateForm, setDateForm, onClose, onReview, onStartCorrect, onSubmitCorrect, onSelect }: {
  entry: TimelineEntry | null;
  detail: { entry: TimelineEntry; related_claims: { id: string; title: string }[]; related_evidence: { id: string; label: string }[]; conflicts: TimelineConflict[] } | null;
  caseId: string;
  correcting: boolean;
  dateForm: { date_as_written: string; normalized_date: string; date_precision: string; note: string };
  setDateForm: (f: { date_as_written: string; normalized_date: string; date_precision: string; note: string }) => void;
  onClose: () => void;
  onReview: (a: "accept" | "reject" | "needs_clarification") => void;
  onStartCorrect: () => void;
  onSubmitCorrect: (e: React.FormEvent) => void;
  onSelect: (eid: string) => void;
}) {
  if (!entry) {
    return (
      <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-sm text-[var(--ink-secondary)]">
        <p className="font-medium text-[var(--ink-primary)]">Details</p>
        <p className="mt-1">Select an event to inspect its occurrence date, source passage, related intelligence and any date conflicts.</p>
      </aside>
    );
  }
  const href = docHref(caseId, entry.document_id, entry.page_number);
  return (
    <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Event · {entry.event_category}</p>
        <button className="text-xs underline" onClick={onClose}>Close</button>
      </div>
      <p className="mt-1 font-medium leading-6">{entry.description}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Tone tone={dateStatusMeta(entry.date_status).tone} label={`${dateStatusMeta(entry.date_status).label} · ${precisionLabel(entry.date_precision)}`} />
        <Tone tone={reviewMeta(entry.review_status).tone} label={reviewMeta(entry.review_status).label} />
      </div>
      <dl className="mt-3 grid gap-1.5 text-sm">
        <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Occurrence</dt><dd className="text-right">{entry.date_as_written || "—"}{entry.normalized_date ? ` (${entry.normalized_date})` : ""}</dd></div>
        <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Document date</dt><dd className="text-right font-mono text-xs">{entry.document_date ?? "unknown"} <span className="text-[var(--ink-secondary)]">(not the event date)</span></dd></div>
        {entry.document_name && (
          <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Source</dt><dd className="text-right font-mono text-xs">{entry.document_name} · p.{entry.page_number ?? "—"}</dd></div>
        )}
        <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Extraction run</dt><dd className="text-right font-mono text-xs">{entry.extraction_run_id.slice(0, 8)}</dd></div>
        <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Confidence</dt><dd className="font-mono">{Math.round(entry.confidence * 100)}%</dd></div>
      </dl>
      {entry.quote_text && <blockquote className="mt-3 border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-2 text-sm">“{entry.quote_text.slice(0, 400)}”</blockquote>}
      {href && <p className="mt-2 text-sm"><Link className="underline" href={href}>Open source document at page {entry.page_number ?? 1}</Link></p>}
      {entry.conflict_group_id && (
        <p className="mt-2 text-xs font-medium" style={{ color: "var(--status-contradicted)" }}>In a potential date conflict — see conflicts below. Neither date is marked correct.</p>
      )}
      {entry.entities.length > 0 && (
        <p className="mt-2 text-xs text-[var(--ink-secondary)]">Involved: {entry.entities.slice(0, 8).join(", ")}</p>
      )}
      {detail && (detail.related_claims.length > 0 || detail.related_evidence.length > 0) && (
        <div className="mt-3 text-sm">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Related intelligence (overlap candidates)</p>
          <ul className="mt-1 grid gap-1 text-[13px]">
            {detail.related_claims.map((rc) => <li key={rc.id}>· Claim: {rc.title.slice(0, 80)}</li>)}
            {detail.related_evidence.map((re) => <li key={re.id}>· Evidence: {re.label.slice(0, 80)}</li>)}
          </ul>
        </div>
      )}
      {detail && detail.conflicts.length > 0 && (
        <div className="mt-3 text-sm">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Date conflicts ({detail.conflicts.length})</p>
          {detail.conflicts.map((cf) => (
            <div key={cf.id} className="mt-1 rounded border border-[var(--line-default)] p-2 text-[13px]">
              {cf.statements.map((s, i) => <p key={i} className="mt-1">“{(s.quote || "").slice(0, 140)}” <span className="font-mono text-xs">({s.date_as_written || "undated"})</span></p>)}
              <p className="mt-1 text-xs text-[var(--ink-secondary)]">{cf.reason}</p>
            </div>
          ))}
        </div>
      )}
      {!correcting ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => onReview("accept")}>Accept</Button>
          <Button variant="ghost" onClick={() => onReview("reject")}>Reject</Button>
          <Button variant="ghost" onClick={onStartCorrect}>Correct date</Button>
        </div>
      ) : (
        <form onSubmit={onSubmitCorrect} className="mt-4 grid gap-2 text-sm">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Human date correction</p>
          <label className="grid gap-1 font-medium">Date as written
            <input required className={inputCls} value={dateForm.date_as_written} onChange={(e) => setDateForm({ ...dateForm, date_as_written: e.target.value })} />
          </label>
          <label className="grid gap-1 font-medium">Normalized (YYYY, YYYY-MM or YYYY-MM-DD)
            <input className={inputCls} placeholder="Leave blank for unknown" value={dateForm.normalized_date} onChange={(e) => setDateForm({ ...dateForm, normalized_date: e.target.value })} />
          </label>
          <label className="grid gap-1 font-medium">Precision
            <select className={inputCls} value={dateForm.date_precision} onChange={(e) => setDateForm({ ...dateForm, date_precision: e.target.value })}>
              {["exact", "month", "year", "range", "relative", "unknown"].map((p) => <option key={p} value={p}>{precisionLabel(p)}</option>)}
            </select>
          </label>
          <label className="grid gap-1 font-medium">Note
            <input className={inputCls} value={dateForm.note} onChange={(e) => setDateForm({ ...dateForm, note: e.target.value })} />
          </label>
          <div className="flex gap-2"><Button type="submit">Save correction</Button></div>
        </form>
      )}
      {entry.reviewer_note && <p className="mt-2 text-xs text-[var(--ink-secondary)]">Reviewer note: {entry.reviewer_note}</p>}
      {entry.entities.length > 4 && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer underline">All involved ({entry.entities.length})</summary>
          <p className="mt-1">{entry.entities.join(", ")}</p>
        </details>
      )}
      <p className="mt-2 text-xs"><button className="underline" onClick={() => onSelect(entry.id)}>Reload entry</button></p>
    </aside>
  );
}
