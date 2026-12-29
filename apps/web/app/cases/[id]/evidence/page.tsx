"use client";
/* Evidence workspace: claim→evidence matrix over a versioned snapshot.
 * SUPPORTS/CHALLENGES describe how a source may relate to a claim — never legal
 * truth. AI suggestions are copper/dashed; human items are solid. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem } from "@/lib/api";
import { reviewMeta } from "@/lib/intelligence";
import { docHref } from "@/lib/graph";
import {
  addManualLink,
  coverageMeta,
  evidenceOriginMeta,
  getClaimEvidence,
  getClaimMap,
  getEvidenceItem,
  getEvidenceOverview,
  listEvidenceItems,
  listEvidenceVersions,
  regenerateEvidence,
  relMeta,
  reviewLink,
  type ClaimEntry,
  type EvidenceLink,
  type EvidenceOverview,
  type EvidenceSnapshot,
  type EvidenceVersion,
  ORIGINS,
  REL_TYPES,
} from "@/lib/evidence";

function Tone({ tone, label }: { tone: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium">
      <span aria-hidden="true" style={{ color: tone }}>●</span>{label}
    </span>
  );
}

type Sel = { kind: "claim" | "evidence"; id: string } | null;

export default function EvidencePage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [ov, setOv] = useState<EvidenceOverview | null>(null);
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState<EvidenceVersion[]>([]);
  const [claims, setClaims] = useState<ClaimEntry[]>([]);
  const [totalClaims, setTotalClaims] = useState(0);
  const [mapPage, setMapPage] = useState(1);
  const [items, setItems] = useState<EvidenceSnapshot[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [itemPage, setItemPage] = useState(1);
  const PER = 20;
  const [tab, setTab] = useState<"matrix" | "items">("matrix");
  const [claimId, setClaimId] = useState("");
  const [rel, setRel] = useState("");
  const [origin, setOrigin] = useState("");
  const [reviewFilter, setReviewFilter] = useState("");
  const [docId, setDocId] = useState("");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<Sel>(null);
  const [detailLinks, setDetailLinks] = useState<EvidenceLink[]>([]);
  const [detailEvidence, setDetailEvidence] = useState<EvidenceSnapshot | null>(null);
  const [detailContradictions, setDetailContradictions] = useState<unknown[]>([]);
  const [manual, setManual] = useState({ claim_id: "", evidence_ref_id: "", evidence_kind: "evidence", relationship_type: "SUPPORTS", note: "" });
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    const [caseR, ovR, versR] = await Promise.all([
      api<{ case: CaseItem }>(`/cases/${id}`),
      getEvidenceOverview(id),
      listEvidenceVersions(id).catch(() => ({ versions: [] as EvidenceVersion[], total: 0 })),
    ]);
    setC(caseR.case);
    setOv(ovR);
    setVersions(versR.versions);
    if (!versionId && ovR.version) setVersionId(ovR.version.id);
    return ovR;
  }, [id, versionId]);

  const loadAll = useCallback(async (vid: string | undefined, f: { claim: string; rel: string; origin: string; review: string; doc: string; q: string }, mp = mapPage, ip = itemPage) => {
    const params: Record<string, string> = { page: String(mp) };
    if (vid) params.version_id = vid;
    if (f.claim) params.claim_id = f.claim;
    if (f.rel) params.relationship_type = f.rel;
    if (f.origin) params.origin = f.origin;
    if (f.review) params.review_status = f.review;
    if (f.doc) params.document_id = f.doc;
    if (f.q) params.q = f.q;
    const [mr, ir] = await Promise.all([getClaimMap(id, params), listEvidenceItems(id, { q: f.q, document_id: f.doc, page: String(ip) })]);
    if (!vid) setVersionId(mr.version.id);
    setClaims(mr.claims);
    setTotalClaims(mr.total);
    setItems(ir.items);
    setTotalItems(ir.total);
    if (mr.claims.length > 0 && !mr.claims.some((e) => e.claim.id === claimId)) setClaimId(mr.claims[0]?.claim.id ?? "");
    setSel(null);
    setDetailLinks([]);
    setDetailEvidence(null);
  }, [id, claimId, mapPage, itemPage]);

  useEffect(() => {
    setLoading(true);
    loadOverview()
      .then((o) => (o.version ? loadAll(o.version.id, { claim: "", rel: "", origin: "", review: "", doc: "", q: "" }) : null))
      .catch((x) => setErr(x.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  function Pager({ page, total, onPage }: { page: number; total: number; onPage: (p: number) => void }) {
    if (total <= PER) return null;
    const pages = Math.ceil(total / PER);
    return <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button><span>Page {page} of {pages} ({total} total)</span><Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button></div>;
  }

  async function applyFilters(e?: React.FormEvent, mp = 1, ip = 1) {
    e?.preventDefault();
    setErr("");
    setMsg("");
    setMapPage(mp); setItemPage(ip);
    try {
      await loadAll(versionId || undefined, { claim: claimId, rel, origin, review: reviewFilter, doc: docId, q }, mp, ip);
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load the evidence map.");
    }
  }

  async function regenerate() {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const r = await regenerateEvidence(id, "manual regeneration from workspace");
      if (r.reused) {
        setMsg("Evidence map is already current — no changes since the last snapshot.");
      } else if (r.queued) {
        setMsg("Regeneration queued on the worker. Refreshing…");
        let settled = false;
        for (let i = 0; i < 20; i++) {
          await new Promise((s) => setTimeout(s, 3000));
          const o = await getEvidenceOverview(id);
          if (o.version && o.version.id !== versionId && o.version.status === "CURRENT") { settled = true; break; }
        }
        if (!settled) setMsg("Regeneration is still running on the worker. Wait a minute, then press Apply filters to fetch the new snapshot.");
      } else if (r.version) {
        setMsg(`Evidence map rebuilt: ${r.version.claim_count} claims, ${r.version.link_count} relationships.`);
      }
      const o = await loadOverview();
      if (o.version) await loadAll(o.version.id, { claim: claimId, rel, origin, review: reviewFilter, doc: docId, q });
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
      await loadAll(vid, { claim: claimId, rel, origin, review: reviewFilter, doc: docId, q });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load that snapshot.");
    }
  }

  async function select(selV: Sel) {
    setSel(selV);
    setErr("");
    setDetailLinks([]);
    setDetailEvidence(null);
    setDetailContradictions([]);
    try {
      if (selV?.kind === "claim") {
        const d = await getClaimEvidence(id, selV.id);
        setDetailLinks(Object.values(d.links).flat() as EvidenceLink[]);
        setDetailContradictions(d.contradictions);
      } else if (selV?.kind === "evidence") {
        const d = await getEvidenceItem(id, selV.id);
        setDetailEvidence(d.evidence);
        setDetailLinks(d.links);
      }
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load details.");
    }
  }

  async function review(selLink: EvidenceLink, action: "accept" | "reject" | "needs_clarification") {
    setErr("");
    try {
      const r = await reviewLink(id, selLink.id, action);
      const upd = (list: EvidenceLink[]) => list.map((l) => (l.id === selLink.id ? r.link : l));
      setClaims((prev) => prev.map((e) => ({
        ...e,
        links: Object.fromEntries(Object.entries(e.links).map(([k, v]) => [k, upd(v)])),
      })));
      setDetailLinks(upd);
      setMsg(action === "accept" ? "Relationship accepted. The decision survives regeneration." : action === "reject" ? "Relationship rejected." : "Flagged as needing clarification.");
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Review failed.");
    }
  }

  async function correctType(selLink: EvidenceLink, relationshipType: string) {
    setErr("");
    try {
      const r = await reviewLink(id, selLink.id, "correct", relationshipType);
      const upd = (list: EvidenceLink[]) => list.map((l) => (l.id === selLink.id ? r.link : l));
      setClaims((prev) => prev.map((e) => ({
        ...e,
        links: Object.fromEntries(Object.entries(e.links).map(([k, v]) => [k, upd(v)])),
      })));
      setDetailLinks(upd);
      setMsg(`Relationship corrected to ${relationshipType}.`);
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Correction failed.");
    }
  }

  async function submitManual(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      await addManualLink(id, manual);
      setMsg("Human-identified relationship saved and materialized in the current snapshot.");
      setManual({ claim_id: "", evidence_ref_id: "", evidence_kind: "evidence", relationship_type: "SUPPORTS", note: "" });
      const o = await loadOverview();
      if (o.version) await loadAll(o.version.id, { claim: claimId, rel, origin, review: reviewFilter, doc: docId, q });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not save the manual link.");
    }
  }

  const version = ov?.version ?? null;
  const isStale = !!ov?.stale;
  const selectedClaim = useMemo(
    () => claims.find((e) => e.claim.id === (sel?.kind === "claim" ? sel.id : claimId)),
    [claims, sel, claimId],
  );

  return (
    <Shell>
      <CaseNav id={id} current="evidence" />

      <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl">Evidence Mapping</h1>
          {c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {versions.length > 1 && (
            <label className="flex items-center gap-1 text-[var(--ink-secondary)]">Snapshot
              <select aria-label="Evidence map snapshot" className={inputCls.replace("w-full", "w-auto")} value={versionId} onChange={(e) => switchVersion(e.target.value)}>
                {versions.map((v) => <option key={v.id} value={v.id}>v{v.version_number} · {v.status}</option>)}
              </select>
            </label>
          )}
          <Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate map"}</Button>
        </div>
      </div>

      {version && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs" role="status">
          <Tone tone={isStale ? "var(--status-disputed)" : "var(--status-verified)"} label={isStale ? "Stale" : version.status === "CURRENT" ? "Current" : version.status} />
          <span className="font-mono">v{version.version_number}</span>
          <span className="text-[var(--ink-secondary)]">
            {version.claim_count} claims · {version.link_count} relationships
            {version.created_at ? ` · generated ${new Date(version.created_at).toLocaleString()}` : ""}
          </span>
        </div>
      )}

      {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

      {loading && <p className="mt-6 text-sm" aria-busy="true">Loading evidence map…</p>}

      {!loading && !version && (
        <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-6">
          <p className="font-medium">No evidence map yet</p>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">Extract intelligence from the case documents first, then generate the evidence map. Every relationship will cite its source passage.</p>
          <div className="mt-4"><Button onClick={regenerate} disabled={busy}>{busy ? "Generating…" : "Generate map"}</Button></div>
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
              <p><span className="font-medium" style={{ color: "var(--status-disputed)" }}>This map is stale.</span> Source documents or intelligence changed since it was generated.</p>
              <div className="mt-2"><Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate now"}</Button></div>
            </div>
          )}

          <dl className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ["Evidence references", String(totalItems), "Extracted references across documents"],
              ["Claims mapped", `${totalClaims} claims`, "Coverage is a workflow state, not a prediction"],
              ["Pending review", String(ov?.pending_reviews ?? 0), "AI suggestions awaiting a human"],
              ["Manual links", String(ov?.manual_links ?? 0), "Human-identified relationships"],
            ].map(([k, v, hint]) => (
              <div key={k} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3">
                <dt className="text-xs uppercase tracking-widest text-[var(--ink-secondary)]">{k}</dt>
                <dd className="mt-1 font-serif text-2xl">{v}</dd>
                <dd className="mt-1 text-xs text-[var(--ink-secondary)]">{hint}</dd>
              </div>
            ))}
          </dl>

          {ov && Object.keys(ov.coverage).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5" aria-label="Coverage summary">
              {Object.entries(ov.coverage).map(([s, n]) => (
                <Tone key={s} tone={coverageMeta(s).tone} label={`${coverageMeta(s).label}: ${n}`} />
              ))}
            </div>
          )}

          <div className="mt-4 flex gap-2 text-sm" role="tablist" aria-label="Evidence view">
            {(["matrix", "items"] as const).map((v) => (
              <button key={v} role="tab" aria-selected={tab === v} onClick={() => setTab(v)}
                className={`rounded-[var(--radius-control)] border px-3 py-1.5 ${tab === v ? "border-[var(--accent-primary)] bg-[var(--surface-sunken)] font-medium text-[var(--accent-primary)]" : "border-[var(--line-default)] bg-[var(--surface-raised)] hover:bg-[var(--surface-sunken)]"}`}>
                {v === "matrix" ? "Claim–evidence matrix" : "Evidence items"}
              </button>
            ))}
          </div>

          <form onSubmit={applyFilters} className="mt-4 grid gap-2 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm md:grid-cols-6">
            <label className="grid gap-1 font-medium md:col-span-2">Search
              <input aria-label="Search claims and evidence" className={inputCls} placeholder="Relief, exhibit, party…" value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
            <label className="grid gap-1 font-medium">Relationship
              <select className={inputCls} value={rel} onChange={(e) => setRel(e.target.value)}>
                <option value="">All</option>
                {REL_TYPES.map((t) => <option key={t} value={t}>{relMeta(t).label}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">Origin
              <select className={inputCls} value={origin} onChange={(e) => setOrigin(e.target.value)}>
                <option value="">All</option>
                {ORIGINS.map((o) => <option key={o} value={o}>{evidenceOriginMeta(o).label}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">Review
              <select className={inputCls} value={reviewFilter} onChange={(e) => setReviewFilter(e.target.value)}>
                <option value="">All</option>
                {["PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION"].map((s) => <option key={s} value={s}>{reviewMeta(s).label}</option>)}
              </select>
            </label>
            <label className="grid gap-1 font-medium">Document
              <select className={inputCls} value={docId} onChange={(e) => setDocId(e.target.value)}>
                <option value="">All</option>
                {(ov?.documents ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
            <div className="flex items-end"><Button type="submit" variant="secondary">Apply</Button></div>
          </form>

          <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_340px]">
            <section aria-label={tab === "matrix" ? "Claim evidence matrix" : "Evidence items"}>
              {tab === "matrix" ? (
                <>
                  <label className="grid max-w-xl gap-1 text-sm font-medium">Legal claim
                    <select aria-label="Select a legal claim" className={inputCls} value={selectedClaim?.claim.id ?? claimId} onChange={(e) => { setClaimId(e.target.value); select({ kind: "claim", id: e.target.value }); }}>
                      {claims.map((e) => <option key={e.claim.id} value={e.claim.id}>
                        {(e.claim.title || "Claim").slice(0, 80)} — {coverageMeta(e.coverage).label}
                      </option>)}
                    </select>
                  </label>
                  <Pager page={mapPage} total={totalClaims} onPage={(p) => applyFilters(undefined, p, itemPage)} />
                  {selectedClaim ? (
                    <div className="mt-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="font-semibold">{selectedClaim.claim.title}</h2>
                        <Tone tone={coverageMeta(selectedClaim.coverage).tone} label={coverageMeta(selectedClaim.coverage).label} />
                      </div>
                      {selectedClaim.claim.relief_requested && (
                        <p className="mt-1 max-w-3xl text-sm text-[var(--ink-secondary)]">Relief: {selectedClaim.claim.relief_requested.slice(0, 300)}</p>
                      )}
                      {selectedClaim.link_total === 0 ? (
                        <p className="mt-4 rounded-[var(--radius-card)] border border-dashed border-[var(--line-default)] p-4 text-sm text-[var(--ink-secondary)]">
                          No identified evidence for this claim. That absence is itself recorded — it is not proof against the claim.
                        </p>
                      ) : (
                        (["SUPPORTS", "CHALLENGES", "CONTRADICTS_CANDIDATE", "CONTEXTUAL", "NEUTRAL", "UNDETERMINED"] as const).map((t) => {
                          const list = selectedClaim.links[t] ?? [];
                          if (!list.length) return null;
                          const needsReview = list.some((l) => l.review_status === "PENDING_REVIEW" || l.review_status === "NEEDS_CLARIFICATION");
                          return (
                            <section key={t} aria-label={`${relMeta(t).label} evidence`} className="mt-4">
                              <h3 className="flex items-center gap-2 text-sm font-semibold">
                                <span aria-hidden="true" style={{ color: relMeta(t).tone }}>{relMeta(t).dashed ? "┄" : "─"}</span>
                                {t === "SUPPORTS" ? "Supporting evidence candidates" : t === "CHALLENGES" ? "Challenging evidence candidates" : t === "CONTRADICTS_CANDIDATE" ? "Potential contradictions" : t === "CONTEXTUAL" ? "Contextual evidence" : `${relMeta(t).label} evidence`}
                                <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">{list.length}</span>
                                {needsReview && <span className="text-xs font-normal text-[var(--status-disputed)]">unreviewed suggestions</span>}
                              </h3>
                              <ul className="mt-2 grid gap-2">
                                {list.map((lnk) => (
                                  <LinkCard key={lnk.id} link={lnk} caseId={id}
                                    onSelect={() => select({ kind: "evidence", id: lnk.evidence_ref_id })}
                                    onReview={(a) => review(lnk, a)}
                                    onCorrect={(rt) => correctType(lnk, rt)} />
                                ))}
                              </ul>
                            </section>
                          );
                        })
                      )}
                    </div>
                  ) : (
                    <p className="mt-4 text-sm text-[var(--ink-secondary)]">Select a claim to inspect its linked evidence.</p>
                  )}
                </>
              ) : (
                <>
                <EvidenceItemsTable items={items} total={totalItems} caseId={id} docNames={ov?.documents ?? []} onSelect={(eid) => select({ kind: "evidence", id: eid })} />
                <Pager page={itemPage} total={totalItems} onPage={(p) => applyFilters(undefined, mapPage, p)} />
                </>
              )}
            </section>

            <EvidenceDetail
              sel={sel}
              claims={claims}
              detailLinks={detailLinks}
              detailEvidence={detailEvidence}
              contradictions={detailContradictions}
              caseId={id}
              onSelectClaim={(cid) => { setClaimId(cid); select({ kind: "claim", id: cid }); }}
              onSelectEvidence={(eid) => select({ kind: "evidence", id: eid })}
              onClose={() => { setSel(null); setDetailLinks([]); setDetailEvidence(null); }}
              onReview={(l, a) => review(l, a)}
            />
          </div>

          <section aria-label="Add a manual relationship" className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
            <h2 className="font-semibold">Add a manually identified relationship</h2>
            <p className="mt-1 text-xs text-[var(--ink-secondary)]">For links the engine missed. Recorded as human-identified with your note; never auto-derived.</p>
            <form onSubmit={submitManual} className="mt-3 grid gap-2 text-sm md:grid-cols-5">
              <label className="grid gap-1 font-medium">Claim
                <select required className={inputCls} value={manual.claim_id} onChange={(e) => setManual({ ...manual, claim_id: e.target.value })}>
                  <option value="">Select…</option>
                  {claims.map((e) => <option key={e.claim.id} value={e.claim.id}>{(e.claim.title || "Claim").slice(0, 60)}</option>)}
                </select>
              </label>
              <label className="grid gap-1 font-medium">Evidence
                <select required className={inputCls} value={manual.evidence_ref_id} onChange={(e) => setManual({ ...manual, evidence_ref_id: e.target.value })}>
                  <option value="">Select…</option>
                  {items.map((it) => <option key={it.id} value={it.id}>{(it.label || it.id).slice(0, 60)}</option>)}
                </select>
                <span className="text-xs font-normal text-[var(--ink-secondary)]">Lists the current Items page ({itemPage}) — page the table above to find more references.</span>
              </label>
              <label className="grid gap-1 font-medium">Relationship
                <select className={inputCls} value={manual.relationship_type} onChange={(e) => setManual({ ...manual, relationship_type: e.target.value })}>
                  {REL_TYPES.map((t) => <option key={t} value={t}>{relMeta(t).label}</option>)}
                </select>
              </label>
              <label className="grid gap-1 font-medium">Note
                <input className={inputCls} placeholder="Why this link…" value={manual.note} onChange={(e) => setManual({ ...manual, note: e.target.value })} />
              </label>
              <div className="flex items-end"><Button type="submit">Save link</Button></div>
            </form>
          </section>
          <p className="mt-6 text-xs text-[var(--ink-secondary)]">May-support and may-challenge describe what a source could bear on — never who wins. Solid lines are explicit or human; dashed copper lines are AI suggestions.</p>
        </>
      )}
    </Shell>
  );
}

function LinkCard({ link, caseId, onSelect, onReview, onCorrect }: {
  link: EvidenceLink; caseId: string;
  onSelect: () => void;
  onReview: (a: "accept" | "reject" | "needs_clarification") => void;
  onCorrect: (rt: string) => void;
}) {
  const m = relMeta(link.relationship_type);
  const o = evidenceOriginMeta(link.origin);
  const label = (link.evidence?.label || link.provenance?.exhibit_ref || "Evidence reference") as string;
  const href = docHref(caseId, link.document_id, link.page_number);
  const [correcting, setCorrecting] = useState(false);
  const [rt, setRt] = useState(link.relationship_type);
  return (
    <li className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span aria-hidden="true" style={{ color: m.tone }}>{m.dashed ? "┄" : "─"}</span>
        <Tone tone={m.tone} label={m.label} />
        <Tone tone={o.tone} label={o.label} />
        <Tone tone={reviewMeta(link.review_status).tone} label={reviewMeta(link.review_status).label} />
        <span className="ml-auto font-mono text-[var(--ink-secondary)]">{Math.round(link.confidence * 100)}%</span>
      </div>
      <button className="mt-1.5 text-left font-medium underline" onClick={onSelect}>{label}</button>
      {link.quote_text && <blockquote className="mt-1.5 border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-2 text-sm">“{link.quote_text.slice(0, 300)}”</blockquote>}
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--ink-secondary)]">
        {href && <Link className="underline" href={href}>{link.document_name || "document"} · p.{link.page_number ?? "—"}</Link>}
        {link.evidence?.presence && <span>Presence: {link.evidence.presence}</span>}
        {link.evidence?.payment_status && <span>Payment: {link.evidence.payment_status}</span>}
      </div>
      {(link.provenance?.reason as string) && <p className="mt-1 text-xs text-[var(--ink-secondary)]">{String(link.provenance.reason)}</p>}
      {(link.provenance?.warning as string) && <p className="mt-1 text-xs" style={{ color: "var(--accent-copper-ink)" }}>{String(link.provenance.warning)}</p>}
      {link.reviewer_note && <p className="mt-1 text-xs text-[var(--ink-secondary)]">Reviewer note: {link.reviewer_note}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button variant="secondary" onClick={() => onReview("accept")}>Accept</Button>
        <Button variant="ghost" onClick={() => onReview("reject")}>Reject</Button>
        <Button variant="ghost" onClick={() => onReview("needs_clarification")}>Needs clarification</Button>
        {!correcting ? (
          <Button variant="ghost" onClick={() => setCorrecting(true)}>Correct type</Button>
        ) : (
          <>
            <select aria-label="Corrected relationship type" className={inputCls.replace("w-full", "w-auto")} value={rt} onChange={(e) => setRt(e.target.value)}>
              {REL_TYPES.map((t) => <option key={t} value={t}>{relMeta(t).label}</option>)}
            </select>
            <Button variant="secondary" onClick={() => { onCorrect(rt); setCorrecting(false); }}>Save</Button>
          </>
        )}
      </div>
    </li>
  );
}

function EvidenceItemsTable({ items, total, caseId, docNames, onSelect }: {
  items: EvidenceSnapshot[]; total: number; caseId: string;
  docNames: { id: string; name: string }[];
  onSelect: (eid: string) => void;
}) {
  const name = (did: string | null) => docNames.find((d) => d.id === did)?.name ?? "document";
  return (
    <>
      <h2 className="font-semibold">Evidence references <span className="font-mono text-xs font-normal text-[var(--ink-secondary)]">{total} total</span></h2>
      <div className="mt-2 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[var(--surface-sunken)]"><tr>
            <th className="p-2 font-medium">Reference</th><th className="p-2 font-medium">Type</th>
            <th className="p-2 font-medium">Presence</th><th className="p-2 font-medium">Source</th>
          </tr></thead>
          <tbody>
            {items.map((it) => {
              const href = docHref(caseId, it.document_id, it.page_number);
              return (
                <tr key={it.id} className="border-t border-[var(--line-default)] align-top">
                  <td className="max-w-[260px] p-2"><button className="text-left font-medium underline" onClick={() => onSelect(it.id)}>{it.label || "(untitled reference)"}</button>
                    {it.exhibit_ref && <span className="ml-2 font-mono text-xs text-[var(--ink-secondary)]">{it.exhibit_ref}</span>}</td>
                  <td className="p-2 font-mono text-xs">{it.evidence_type || it.kind}</td>
                  <td className="p-2 text-xs">{it.presence === "attached" ? "Attached to document" : it.presence === "contained" ? "Contained in document" : it.presence === "mentioned" ? "Mentioned" : "Availability unclear"}</td>
                  <td className="p-2 text-xs">{href ? <Link className="underline" href={href}>{name(it.document_id)} · p.{it.page_number ?? "—"}</Link> : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function EvidenceDetail({ sel, claims, detailLinks, detailEvidence, contradictions, caseId, onSelectClaim, onSelectEvidence, onClose, onReview }: {
  sel: { kind: "claim" | "evidence"; id: string } | null;
  claims: ClaimEntry[];
  detailLinks: EvidenceLink[];
  detailEvidence: EvidenceSnapshot | null;
  contradictions: unknown[];
  caseId: string;
  onSelectClaim: (cid: string) => void;
  onSelectEvidence: (eid: string) => void;
  onClose: () => void;
  onReview: (l: EvidenceLink, a: "accept" | "reject" | "needs_clarification") => void;
}) {
  const [showAllContra, setShowAllContra] = useState(false);
  const [showAllLinks, setShowAllLinks] = useState(false);
  if (!sel) {
    return (
      <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-sm text-[var(--ink-secondary)]">
        <p className="font-medium text-[var(--ink-primary)]">Details</p>
        <p className="mt-1">Select a claim or an evidence reference to inspect provenance, review state and linked items.</p>
      </aside>
    );
  }
  const ev = detailEvidence;
  const claimEntry = sel.kind === "claim" ? claims.find((e) => e.claim.id === sel.id) : null;
  const title = sel.kind === "claim" ? claimEntry?.claim.title ?? "Claim" : ev?.label ?? "Evidence";
  const href = ev ? docHref(caseId, ev.document_id, ev.page_number) : null;
  return (
    <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">{sel.kind === "claim" ? "Claim" : "Evidence"}</p>
        <button className="text-xs underline" onClick={onClose}>Close</button>
      </div>
      <p className="mt-1 font-medium leading-6">{title}</p>
      {ev && (
        <>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Tone tone="var(--ink-secondary)" label={ev.evidence_type || ev.kind} />
            <Tone tone="var(--accent-copper-ink)" label={ev.presence === "attached" ? "Attached — document in file" : ev.presence === "contained" ? "Contained — document in file" : ev.presence === "mentioned" ? "Mentioned only" : "Availability unclear"} />
          </div>
          {ev.description && <p className="mt-2 text-sm">{ev.description.slice(0, 400)}</p>}
          {ev.quote_text && <blockquote className="mt-2 border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-2 text-sm">“{ev.quote_text.slice(0, 400)}”</blockquote>}
          {href && <p className="mt-2 text-sm"><Link className="underline" href={href}>Open source document at page {ev.page_number ?? 1}</Link></p>}
        </>
      )}
      {claimEntry && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          <Tone tone={coverageMeta(claimEntry.coverage).tone} label={coverageMeta(claimEntry.coverage).label} />
          {claimEntry.claim.claim_kind && <Tone tone="var(--ink-secondary)" label={claimEntry.claim.claim_kind} />}
        </div>
      )}
      {contradictions.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Related contradictions ({contradictions.length})</p>
          <ul className="mt-1 grid gap-1 text-[13px]">
            {(contradictions as { id: string; reason: string }[]).slice(0, showAllContra ? contradictions.length : 5).map((cd) => (
              <li key={cd.id} className="border-l-2 border-[var(--line-default)] pl-2">{cd.reason.slice(0, 160)}</li>
            ))}
          </ul>
          {contradictions.length > 5 && <button className="mt-1 text-xs underline" onClick={() => setShowAllContra((s) => !s)}>{showAllContra ? "Show fewer" : `Show all ${contradictions.length}`}</button>}
        </div>
      )}
      {detailLinks.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Relationships ({detailLinks.length})</p>
          <ul className="mt-1 grid gap-2">
            {detailLinks.slice(0, showAllLinks ? detailLinks.length : 10).map((l) => (
              <li key={l.id} className="rounded border border-[var(--line-default)] p-2 text-[13px]">
                <span style={{ color: relMeta(l.relationship_type).tone }}>{relMeta(l.relationship_type).dashed ? "┄" : "─"}</span>{" "}
                {relMeta(l.relationship_type).label} · {evidenceOriginMeta(l.origin).label}
                <div className="mt-1 text-xs text-[var(--ink-secondary)]">
                  {sel.kind === "claim"
                    ? <button className="underline" onClick={() => onSelectEvidence(l.evidence_ref_id)}>{(l.evidence?.label as string) || l.evidence_ref_id}</button>
                    : <button className="underline" onClick={() => onSelectClaim(l.claim_id)}>{(l.claim?.title as string) || l.claim_id}</button>}
                  {" · "}{reviewMeta(l.review_status).label}
                </div>
                {(l.review_status === "PENDING_REVIEW" || l.review_status === "NEEDS_CLARIFICATION") && (
                  <div className="mt-1.5 flex gap-2">
                    <Button variant="secondary" onClick={() => onReview(l, "accept")}>Accept</Button>
                    <Button variant="ghost" onClick={() => onReview(l, "reject")}>Reject</Button>
                    <Button variant="ghost" onClick={() => onReview(l, "needs_clarification")}>Needs clarification</Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {detailLinks.length > 10 && <button className="mt-1 text-xs underline" onClick={() => setShowAllLinks((s) => !s)}>{showAllLinks ? "Show fewer" : `Show all ${detailLinks.length}`}</button>}
        </div>
      )}
    </aside>
  );
}
