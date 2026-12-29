"use client";
/* Master Case Graph workspace: canvas + list views over a versioned snapshot.
 * Every node and edge links its source document and page; inferred items are
 * dashed and copper, contradictions are review flags, never verdicts. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell"; import { CaseNav } from "@/components/case-nav";
import { api, type CaseItem } from "@/lib/api";
import { reviewMeta } from "@/lib/intelligence";
import {
  docHref,
  edgeMeta,
  getNeighborhood,
  getOverview,
  listEdges,
  listNodes,
  listVersions,
  layoutGraph,
  nodeMeta,
  originMeta,
  regenerateGraph,
  reviewEdge,
  reviewNode,
  statusTone,
  type GraphEdge,
  type GraphNode,
  type GraphOverview,
  type GraphVersion,
  NODE_TYPES,
} from "@/lib/graph";

type Sel = { kind: "node" | "edge"; id: string } | null;

const CONF_OPTIONS = [
  { v: "", label: "Any confidence" },
  { v: "0.5", label: "≥ 50%" },
  { v: "0.7", label: "≥ 70%" },
  { v: "0.9", label: "≥ 90%" },
];

function Tone({ tone, label }: { tone: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium">
      <span aria-hidden="true" style={{ color: tone }}>●</span>{label}
    </span>
  );
}

export default function GraphPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [ov, setOv] = useState<GraphOverview | null>(null);
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState<GraphVersion[]>([]);
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [totalNodes, setTotalNodes] = useState(0);
  const [totalEdges, setTotalEdges] = useState(0);
  const [view, setView] = useState<"canvas" | "list">("canvas");
  const [sel, setSel] = useState<Sel>(null);
  const [detail, setDetail] = useState<{ node?: GraphNode; edge?: GraphEdge; related: GraphNode[]; relEdges: GraphEdge[] } | null>(null);
  // Filters
  const [q, setQ] = useState("");
  const [nodeTypes, setNodeTypes] = useState<string[]>([]);
  const [edgeTypes, setEdgeTypes] = useState<string[]>([]);
  const [review, setReview] = useState("");
  const [origin, setOrigin] = useState("");
  const [docId, setDocId] = useState("");
  const [minConf, setMinConf] = useState("");
  // Canvas state
  const [pan, setPan] = useState({ x: 0, y: 0, k: 1 });
  const [hidden, setHidden] = useState<string[]>([]);
  const [extraNodes, setExtraNodes] = useState<GraphNode[]>([]);
  const [extraEdges, setExtraEdges] = useState<GraphEdge[]>([]);
  const [listPage, setListPage] = useState(1);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const drag = useRef<{ sx: number; sy: number; px: number; py: number } | null>(null);

  const loadOverview = useCallback(async () => {
    const [caseR, ovR, versR] = await Promise.all([
      api<{ case: CaseItem }>(`/cases/${id}`),
      getOverview(id),
      listVersions(id).catch(() => ({ versions: [] as GraphVersion[], total: 0 })),
    ]);
    setC(caseR.case);
    setOv(ovR);
    setVersions(versR.versions);
    if (!versionId && ovR.version) setVersionId(ovR.version.id);
    return ovR;
  }, [id, versionId]);

  const loadGraph = useCallback(async (vid: string | undefined, f: { q: string; review: string; origin: string; doc: string; conf: string; nodeType?: string; edgeType?: string }) => {
    const params: Record<string, string> = {};
    if (vid) params.version_id = vid;
    if (f.q) params.q = f.q;
    if (f.review) params.review_status = f.review;
    if (f.origin) params.origin = f.origin;
    if (f.doc) params.document_id = f.doc;
    if (f.conf) params.min_confidence = f.conf;
    // Single-type selections filter server-side (the API takes one type each);
    // multi-selects still narrow client-side over the fetched window.
    // Note: listNodes ignores edge_type and listEdges ignores node_type.
    if (f.nodeType) params.node_type = f.nodeType;
    if (f.edgeType) params.edge_type = f.edgeType;
    const [nr, er] = await Promise.all([listNodes(id, params), listEdges(id, params)]);
    if (!vid) setVersionId(nr.version.id);
    setNodes(nr.nodes);
    setEdges(er.edges);
    setTotalNodes(nr.total);
    setTotalEdges(er.total);
    setExtraNodes([]);
    setExtraEdges([]);
    setHidden([]);
    setSel(null);
    setDetail(null);
  }, [id]);

  useEffect(() => {
    setLoading(true);
    loadOverview()
      .then((o) => (o.version ? loadGraph(o.version.id, { q: "", review: "", origin: "", doc: "", conf: "" }) : null))
      .catch((x) => setErr(x.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  async function applyFilters(e?: React.FormEvent) {
    e?.preventDefault();
    setErr("");
    setMsg("");
    setListPage(1);
    try {
      await loadGraph(versionId || undefined, {
        q, review, origin, doc: docId, conf: minConf,
        nodeType: nodeTypes.length === 1 ? nodeTypes[0]! : "",
        edgeType: edgeTypes.length === 1 ? edgeTypes[0]! : "",
      });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load the graph.");
    }
  }

  async function regenerate() {
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const r = await regenerateGraph(id, "manual regeneration from workspace");
      if (r.reused) {
        setMsg("Graph is already current — no changes since the last snapshot.");
      } else if (r.queued) {
        setMsg("Regeneration queued on the worker. Refreshing…");
        let settled = false;
        for (let i = 0; i < 20; i++) {
          await new Promise((s) => setTimeout(s, 3000));
          const o = await getOverview(id);
          if (o.version && o.version.id !== versionId && o.version.status === "CURRENT") { settled = true; break; }
        }
        if (!settled) setMsg("Regeneration is still running on the worker. Wait a minute, then press Apply filters to fetch the new snapshot.");
      } else if (r.version) {
        setMsg(`Graph rebuilt: snapshot v${r.version.version_number} (${r.version.node_count} nodes, ${r.version.edge_count} edges).`);
      }
      const o = await loadOverview();
      if (o.version) await loadGraph(o.version.id, { q, review, origin, doc: docId, conf: minConf, nodeType: nodeTypes.length === 1 ? nodeTypes[0]! : "", edgeType: edgeTypes.length === 1 ? edgeTypes[0]! : "" });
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
      await loadGraph(vid, { q, review, origin, doc: docId, conf: minConf, nodeType: nodeTypes.length === 1 ? nodeTypes[0]! : "", edgeType: edgeTypes.length === 1 ? edgeTypes[0]! : "" });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load that snapshot.");
    }
  }

  async function select(kind: "node" | "edge", nid: string) {
    setSel({ kind, id: nid });
    setErr("");
    try {
      if (kind === "node") {
        const nb = await getNeighborhood(id, nid, 1);
        setDetail({ node: nb.root, related: nb.nodes.filter((n) => n.id !== nid), relEdges: nb.edges });
      } else {
        const e = [...edges, ...extraEdges].find((x) => x.id === nid);
        if (!e) return;
        const pool = [...nodes, ...extraNodes];
        const a = pool.find((n) => n.id === e.source_node_id);
        const b = pool.find((n) => n.id === e.target_node_id);
        setDetail({ edge: e, related: [a, b].filter((n): n is GraphNode => !!n), relEdges: [e] });
      }
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not load details.");
    }
  }

  async function expand(nodeId: string) {
    setErr("");
    try {
      const nb = await getNeighborhood(id, nodeId, 1);
      setExtraNodes((prev) => {
        const have = new Set([...nodes, ...prev].map((n) => n.id));
        return [...prev, ...nb.nodes.filter((n) => !have.has(n.id))];
      });
      setExtraEdges((prev) => {
        const have = new Set([...edges, ...prev].map((e) => e.id));
        return [...prev, ...nb.edges.filter((e) => !have.has(e.id))];
      });
      setMsg(`Expanded the neighborhood of the selected node (${nb.nodes.length} nearby nodes).`);
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not expand the neighborhood.");
    }
  }

  async function reviewSel(action: "accept" | "reject" | "needs_clarification" | "correct", note = "", correctedLabel = "") {
    if (!sel) return;
    setErr("");
    try {
      if (sel.kind === "node") {
        const r = await reviewNode(id, sel.id, action, note, correctedLabel);
        setNodes((prev) => prev.map((n) => (n.id === sel.id ? r.node : n)));
        setDetail((d) => (d?.node ? { ...d, node: r.node } : d));
        setMsg(action === "accept" ? "Node accepted. The decision survives regeneration." : action === "reject" ? "Node rejected. The decision survives regeneration." : action === "needs_clarification" ? "Flagged as needing clarification." : "Label corrected; the original is preserved in the override record.");
      } else {
        if (action === "correct") { setErr("Only node labels can be corrected; accept, reject, or flag the relationship instead."); return; }
        const r = await reviewEdge(id, sel.id, action, note);
        setEdges((prev) => prev.map((e) => (e.id === sel.id ? r.edge : e)));
        setDetail((d) => (d?.edge ? { ...d, edge: r.edge } : d));
        setMsg(action === "accept" ? "Relationship accepted." : action === "reject" ? "Relationship rejected." : "Flagged as needing clarification.");
      }
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Review failed.");
    }
  }

  const visibleNodes = useMemo(() => {
    const pool = [...nodes, ...extraNodes];
    const hide = new Set(hidden);
    return pool.filter(
      (n) => !hide.has(n.id) && (nodeTypes.length === 0 || nodeTypes.includes(n.node_type)),
    );
  }, [nodes, extraNodes, hidden, nodeTypes]);

  const visibleEdges = useMemo(() => {
    const have = new Set(visibleNodes.map((n) => n.id));
    const pool = [...edges, ...extraEdges];
    return pool.filter(
      (e) =>
        have.has(e.source_node_id) &&
        have.has(e.target_node_id) &&
        (edgeTypes.length === 0 || edgeTypes.includes(e.edge_type)),
    );
  }, [edges, extraEdges, visibleNodes, edgeTypes]);

  const placed = useMemo(() => layoutGraph(visibleNodes), [visibleNodes]);
  const canvasW = useMemo(() => placed.reduce((m, p) => Math.max(m, p.x + p.w), 320) + 24, [placed]);
  const canvasH = useMemo(() => placed.reduce((m, p) => Math.max(m, p.y + p.h), 240) + 24, [placed]);

  const contradictions = useMemo(
    () => [...edges, ...extraEdges].filter((e) => e.edge_type === "CONTRADICTS_CANDIDATE"),
    [edges, extraEdges],
  );

  const version = ov?.version ?? null;
  const isStale = !!ov?.stale;

  function toggle(list: string[], v: string, set: (x: string[]) => void) {
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  }

  return (
    <Shell>
      <CaseNav id={id} current="graph" />

      <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl">Master Case Graph</h1>
          {c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {versions.length > 1 && (
            <label className="flex items-center gap-1 text-[var(--ink-secondary)]">Snapshot
              <select aria-label="Graph snapshot" className={inputCls.replace("w-full", "w-auto")} value={versionId} onChange={(e) => switchVersion(e.target.value)}>
                {versions.map((v) => <option key={v.id} value={v.id}>v{v.version_number} · {v.status}</option>)}
              </select>
            </label>
          )}
          <Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate graph"}</Button>
        </div>
      </div>

      {version && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs" role="status">
          <Tone tone={statusTone(isStale ? "STALE" : version.status)} label={isStale ? "Stale" : version.status === "CURRENT" ? "Current" : version.status} />
          <span className="font-mono">v{version.version_number}</span>
          <span className="text-[var(--ink-secondary)]">
            {version.node_count} nodes · {version.edge_count} edges
            {version.created_at ? ` · generated ${new Date(version.created_at).toLocaleString()}` : ""}
          </span>
        </div>
      )}

      {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

      {loading && <p className="mt-6 text-sm" aria-busy="true">Loading case graph…</p>}

      {!loading && !version && (
        <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-6">
          <p className="font-medium">No graph snapshot yet</p>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">Extract intelligence from the case documents first, then generate the Master Case Graph. Every node and edge will cite its source document and page.</p>
          <div className="mt-4"><Button onClick={regenerate} disabled={busy}>{busy ? "Generating…" : "Generate graph"}</Button></div>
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
              <p><span className="font-medium" style={{ color: "var(--status-disputed)" }}>This snapshot is stale.</span> Source documents or intelligence changed since it was generated.</p>
              <div className="mt-2"><Button variant="secondary" disabled={busy} onClick={regenerate}>{busy ? "Regenerating…" : "Regenerate now"}</Button></div>
            </div>
          )}

          <div className="mt-4 flex gap-2 text-sm" role="tablist" aria-label="Graph view">
            {(["canvas", "list"] as const).map((v) => (
              <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}
                className={`rounded-[var(--radius-control)] border px-3 py-1.5 ${view === v ? "border-[var(--accent-primary)] bg-[var(--surface-sunken)] font-medium text-[var(--accent-primary)]" : "border-[var(--line-default)] bg-[var(--surface-raised)] hover:bg-[var(--surface-sunken)]"}`}>
                {v === "canvas" ? "Graph canvas" : "List view"}
              </button>
            ))}
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-[250px_1fr_320px]">
            <aside aria-label="Graph filters" className="lg:sticky lg:top-4 lg:self-start">
              <form onSubmit={applyFilters} className="grid gap-3 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3">
                <label className="grid gap-1 text-sm font-medium">Search nodes
                  <input aria-label="Search nodes" className={inputCls} placeholder="Person, fact, claim…" value={q} onChange={(e) => setQ(e.target.value)} />
                </label>
                <details className="text-sm">
                  <summary className="cursor-pointer font-medium">Node types ({nodeTypes.length || "all"})</summary>
                  <div className="mt-2 grid gap-1">
                    {NODE_TYPES.map((t) => (
                      <label key={t} className="flex items-center gap-2 text-[13px]">
                        <input type="checkbox" checked={nodeTypes.includes(t)} onChange={() => toggle(nodeTypes, t, setNodeTypes)} />
                        {nodeMeta(t).label}
                        <span className="font-mono text-xs text-[var(--ink-secondary)]">{ov?.type_counts[t] ?? 0}</span>
                      </label>
                    ))}
                  </div>
                </details>
                <details className="text-sm">
                  <summary className="cursor-pointer font-medium">Relationships ({edgeTypes.length || "all"})</summary>
                  <div className="mt-2 grid gap-1">
                    {["ALLEGES", "ADMITS", "DENIES", "CLAIMED_BY", "PARTICIPATED_IN", "CONTAINS", "INVOLVES", "CITES", "ATTACHED_TO", "SUPPORTS", "CONTRADICTS_CANDIDATE", "POSSIBLE_MATCH", "RELATES_TO"].map((t) => (
                      <label key={t} className="flex items-center gap-2 text-[13px]">
                        <input type="checkbox" checked={edgeTypes.includes(t)} onChange={() => toggle(edgeTypes, t, setEdgeTypes)} />
                        {edgeMeta(t).label}
                      </label>
                    ))}
                  </div>
                </details>
                <label className="grid gap-1 text-sm font-medium">Review status
                  <select className={inputCls} value={review} onChange={(e) => setReview(e.target.value)}>
                    <option value="">All</option>
                    {["PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION"].map((s) => <option key={s} value={s}>{reviewMeta(s).label}</option>)}
                  </select>
                </label>
                <label className="grid gap-1 text-sm font-medium">Origin
                  <select className={inputCls} value={origin} onChange={(e) => setOrigin(e.target.value)}>
                    <option value="">Explicit + inferred</option>
                    <option value="EXPLICIT">Explicit only</option>
                    <option value="AI_INFERRED">AI-inferred only</option>
                  </select>
                </label>
                <label className="grid gap-1 text-sm font-medium">Source document
                  <select className={inputCls} value={docId} onChange={(e) => setDocId(e.target.value)}>
                    <option value="">All documents</option>
                    {(ov?.documents ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </label>
                <label className="grid gap-1 text-sm font-medium">Confidence
                  <select className={inputCls} value={minConf} onChange={(e) => setMinConf(e.target.value)}>
                    {CONF_OPTIONS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
                  </select>
                </label>
                <Button type="submit" variant="secondary">Apply filters</Button>
                {(totalNodes > 200 || totalEdges > 200) && (
                  <p className="text-xs text-[var(--ink-secondary)]">Large case: showing the first 200 nodes and edges. A single checked type filters on the server; multiple checked types narrow the fetched window, or use list view.</p>
                )}
              </form>
            </aside>

            <section aria-label={view === "canvas" ? "Graph canvas" : "Graph list"}>
              {view === "canvas" ? (
                <CanvasView
                  placed={placed} edges={visibleEdges} sel={sel} pan={pan} setPan={setPan} drag={drag}
                  canvasW={canvasW} canvasH={canvasH} caseId={id}
                  onSelect={select} onExpand={expand} onHide={(nid) => setHidden((h) => [...h, nid])}
                  onReset={() => { setHidden([]); setExtraNodes([]); setExtraEdges([]); setSel(null); setDetail(null); setPan({ x: 0, y: 0, k: 1 }); }}
                />
              ) : (
                <ListView
                  nodes={visibleNodes} edges={visibleEdges} totalNodes={totalNodes} totalEdges={totalEdges}
                  caseId={id} page={listPage} setPage={setListPage} onSelect={select} sel={sel}
                />
              )}
              {contradictions.length > 0 && (
                <section aria-label="Potential contradictions" className="mt-4">
                  <h2 className="font-semibold">Potential contradictions <span className="font-mono text-xs text-[var(--ink-secondary)]">{contradictions.length}</span></h2>
                  <ul className="mt-2 grid gap-2">
                    {contradictions.slice(0, 5).map((e) => (
                      <li key={e.id} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3 text-sm">
                        <p className="text-xs font-medium uppercase tracking-widest" style={{ color: "var(--status-contradicted)" }}>Potential contradiction — requires human review</p>
                        <p className="mt-2 text-[13px]">“{String(e.provenance.statement_a ?? e.quote_text).slice(0, 220)}”</p>
                        <p className="mt-1 text-[13px]">“{String(e.provenance.statement_b ?? "").slice(0, 220)}”</p>
                        <p className="mt-1 text-xs text-[var(--ink-secondary)]">{String(e.provenance.reason ?? "")}</p>
                        <button className="mt-2 text-xs underline" onClick={() => select("edge", e.id)}>Inspect relationship</button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </section>

            <DetailPanel detail={detail} sel={sel} caseId={id} onReview={reviewSel} onExpand={expand} onClose={() => { setSel(null); setDetail(null); }} />
          </div>
          <p className="mt-6 text-xs text-[var(--ink-secondary)]">Allegations remain allegations here — nothing in this graph decides what is true. Dashed copper lines are AI-inferred suggestions; solid lines quote the source. Every item links its document and page.</p>
        </>
      )}
    </Shell>
  );
}

function NodeShape({ x, y, w, h, type, selected, tone }: { x: number; y: number; w: number; h: number; type: string; selected: boolean; tone: string }) {
  const stroke = selected ? "var(--accent-primary)" : tone;
  const sw = selected ? 2.5 : 1.25;
  const common = { stroke, strokeWidth: sw, fill: nodeMeta(type).fill };
  const shape = nodeMeta(type).shape;
  if (shape === "circle") return <circle cx={x + w / 2} cy={y + h / 2} r={Math.min(w, h) / 2} {...common} />;
  if (shape === "diamond") {
    const cx = x + w / 2;
    const cy = y + h / 2;
    return <polygon points={`${cx},${y} ${x + w},${cy} ${cx},${y + h} ${x},${cy}`} {...common} />;
  }
  if (shape === "pill") return <rect x={x} y={y} width={w} height={h} rx={h / 2} {...common} />;
  if (shape === "doc") return <path d={`M${x} ${y} h${w - 12} l12 12 v${h - 12} h-${w} z`} {...common} />;
  if (shape === "square") return <rect x={x} y={y} width={w} height={h} rx={4} {...common} />;
  return <rect x={x} y={y} width={w} height={h} rx={8} {...common} />;
}

function reviewTone(status: string) {
  return reviewMeta(status).tone;
}

function CanvasView({ placed, edges, sel, pan, setPan, drag, canvasW, canvasH, caseId, onSelect, onExpand, onHide, onReset }: {
  placed: { node: GraphNode; x: number; y: number; w: number; h: number }[];
  edges: GraphEdge[]; sel: Sel; pan: { x: number; y: number; k: number };
  setPan: (p: { x: number; y: number; k: number }) => void;
  drag: React.MutableRefObject<{ sx: number; sy: number; px: number; py: number } | null>;
  canvasW: number; canvasH: number; caseId: string;
  onSelect: (kind: "node" | "edge", id: string) => void;
  onExpand: (id: string) => void; onHide: (id: string) => void; onReset: () => void;
}) {
  const byId = new Map(placed.map((p) => [p.node.id, p]));
  const zoom = (f: number) => setPan({ ...pan, k: Math.min(2.5, Math.max(0.4, pan.k * f)) });

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Button variant="secondary" onClick={() => zoom(1.2)}>Zoom in</Button>
        <Button variant="secondary" onClick={() => zoom(1 / 1.2)}>Zoom out</Button>
        <Button variant="secondary" onClick={() => setPan({ x: 0, y: 0, k: 1 })}>Fit to view</Button>
        <Button variant="ghost" onClick={onReset}>Show complete graph</Button>
        <span className="text-[var(--ink-secondary)]">{placed.length} nodes · {edges.length} relationships</span>
      </div>
      <div
        className="mt-2 overflow-hidden rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)]"
        style={{ height: 520, cursor: "grab" }}
        role="application"
        aria-label="Interactive case graph. Tab to the list view for a table alternative."
        onMouseDown={(e) => { drag.current = { sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y }; }}
        onMouseMove={(e) => { if (drag.current) setPan({ ...pan, x: drag.current.px + (e.clientX - drag.current.sx), y: drag.current.py + (e.clientY - drag.current.sy) }); }}
        onMouseUp={() => { drag.current = null; }}
        onMouseLeave={() => { drag.current = null; }}
      >
        <svg width="100%" height="100%" viewBox={`${-pan.x} ${-pan.y} ${canvasW / pan.k} ${canvasH / pan.k}`} aria-hidden={false}>
          <defs>
            <marker id="g-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 9 5 L 0 9 z" fill="var(--ink-secondary)" />
            </marker>
          </defs>
          {edges.map((e) => {
            const a = byId.get(e.source_node_id);
            const b = byId.get(e.target_node_id);
            if (!a || !b) return null;
            const m = edgeMeta(e.edge_type);
            const x1 = a.x + a.w / 2;
            const y1 = a.y + a.h / 2;
            const x2 = b.x + b.w / 2;
            const y2 = b.y + b.h / 2;
            const mx = (x1 + x2) / 2;
            const my = (y1 + y2) / 2 - 18;
            const isSel = sel?.kind === "edge" && sel.id === e.id;
            return (
              <g key={e.id} onClick={(ev) => { ev.stopPropagation(); onSelect("edge", e.id); }} style={{ cursor: "pointer" }}>
                <title>{m.label} ({e.origin === "AI_INFERRED" ? "AI-inferred" : "explicit"})</title>
                <path d={`M${x1} ${y1} Q${mx} ${my} ${x2} ${y2}`} fill="none"
                  stroke={isSel ? "var(--accent-primary)" : m.tone} strokeWidth={isSel ? 2.5 : 1.25}
                  strokeDasharray={m.dashed ? "6 4" : undefined} markerEnd="url(#g-arrow)" opacity={0.85} />
              </g>
            );
          })}
          {placed.map((p) => {
            const isSel = sel?.kind === "node" && sel.id === p.node.id;
            const cx = p.x + p.w / 2;
            const cy = p.y + p.h / 2;
            const label = p.node.label.length > 26 ? `${p.node.label.slice(0, 26)}…` : p.node.label;
            return (
              <g key={p.node.id} style={{ cursor: "pointer" }}
                onClick={(e) => { e.stopPropagation(); onSelect("node", p.node.id); }}
                onDoubleClick={(e) => { e.stopPropagation(); onExpand(p.node.id); }}>
                <title>{`${p.node.label} — ${nodeMeta(p.node.node_type).label}. Double-click to expand.`}</title>
                <NodeShape x={p.x} y={p.y} w={p.w} h={p.h} type={p.node.node_type} selected={isSel} tone={reviewTone(p.node.review_status)} />
                <text x={cx} y={cy - 2} textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--ink-primary)">
                  {label.slice(0, 24)}
                </text>
                <text x={cx} y={cy + 13} textAnchor="middle" fontSize="9" fill="var(--ink-secondary)">
                  {nodeMeta(p.node.node_type).label}
                  {p.node.epistemic ? ` · ${p.node.epistemic.toLowerCase().replaceAll("_", " ")}` : ""}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      {sel?.kind === "node" && (
        <div className="mt-2 flex flex-wrap gap-2 text-xs">
          <Button variant="secondary" onClick={() => onExpand(sel.id)}>Expand neighborhood</Button>
          <Button variant="ghost" onClick={() => onHide(sel.id)}>Hide node</Button>
          {(() => {
            const n = placed.find((p) => p.node.id === sel.id)?.node;
            const href = n ? docHref(caseId, n.document_id, n.page_number) : null;
            return href ? <Link className="underline self-center" href={href}>Open source page</Link> : null;
          })()}
        </div>
      )}
      <p className="mt-2 text-xs text-[var(--ink-secondary)]">Click a node or relationship for provenance. Double-click a node to expand its neighborhood. Solid lines quote the source; dashed copper lines are inferred.</p>
    </div>
  );
}

function ListView({ nodes, edges, totalNodes, totalEdges, caseId, page, setPage, onSelect, sel }: {
  nodes: GraphNode[]; edges: GraphEdge[]; totalNodes: number; totalEdges: number;
  caseId: string; page: number; setPage: (p: number) => void;
  onSelect: (kind: "node" | "edge", id: string) => void; sel: Sel;
}) {
  const PER = 20;
  const rows = [...nodes].sort((a, b) => a.node_type.localeCompare(b.node_type) || a.label.localeCompare(b.label));
  const slice = rows.slice((page - 1) * PER, page * PER);
  const pages = Math.max(1, Math.ceil(rows.length / PER));
  return (
    <div>
      <h2 className="font-semibold">Nodes <span className="font-mono text-xs text-[var(--ink-secondary)]">{totalNodes} total · {nodes.length} in view</span></h2>
      <div className="mt-2 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[var(--surface-sunken)]"><tr>
            <th className="p-2 font-medium">Label</th><th className="p-2 font-medium">Type</th>
            <th className="p-2 font-medium">Origin</th><th className="p-2 font-medium">Confidence</th>
            <th className="p-2 font-medium">Status</th><th className="p-2 font-medium">Source</th>
          </tr></thead>
          <tbody>
            {slice.map((n) => {
              const href = docHref(caseId, n.document_id, n.page_number);
              return (
                <tr key={n.id} className={`border-t border-[var(--line-default)] align-top ${sel?.kind === "node" && sel.id === n.id ? "bg-[var(--surface-sunken)]" : ""}`}>
                  <td className="max-w-[260px] p-2"><button className="text-left font-medium underline" onClick={() => onSelect("node", n.id)}>{n.label}</button>
                    {n.epistemic && <span className="ml-2 font-mono text-xs text-[var(--ink-secondary)]">{n.epistemic}</span>}</td>
                  <td className="p-2 font-mono text-xs">{nodeMeta(n.node_type).label}</td>
                  <td className="p-2"><Tone tone={originMeta(n.origin).tone} label={originMeta(n.origin).label} /></td>
                  <td className="p-2 font-mono text-xs">{Math.round(n.confidence * 100)}%</td>
                  <td className="p-2"><Tone tone={reviewTone(n.review_status)} label={reviewMeta(n.review_status).label} /></td>
                  <td className="p-2 text-xs">{href ? <Link className="underline" href={href}>{n.document_name || "document"} · p.{n.page_number ?? "—"}</Link> : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="mt-2 flex items-center gap-3 text-sm">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {page} of {pages}</span>
          <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
      <h2 className="mt-6 font-semibold">Relationships <span className="font-mono text-xs text-[var(--ink-secondary)]">{totalEdges} total · {edges.length} in view</span></h2>
      <div className="mt-2 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[var(--surface-sunken)]"><tr>
            <th className="p-2 font-medium">Relationship</th><th className="p-2 font-medium">Origin</th>
            <th className="p-2 font-medium">Confidence</th><th className="p-2 font-medium">Status</th><th className="p-2 font-medium">Evidence</th>
          </tr></thead>
          <tbody>
            {edges.slice(0, 60).map((e) => (
              <tr key={e.id} className={`border-t border-[var(--line-default)] align-top ${sel?.kind === "edge" && sel.id === e.id ? "bg-[var(--surface-sunken)]" : ""}`}>
                <td className="p-2"><button className="text-left font-medium underline" onClick={() => onSelect("edge", e.id)}>{edgeMeta(e.edge_type).label}</button>
                  <span className="ml-2 font-mono text-xs text-[var(--ink-secondary)]">{e.edge_key.slice(0, 60)}</span></td>
                <td className="p-2"><Tone tone={originMeta(e.origin).tone} label={originMeta(e.origin).label} /></td>
                <td className="p-2 font-mono text-xs">{Math.round(e.confidence * 100)}%</td>
                <td className="p-2"><Tone tone={reviewTone(e.review_status)} label={reviewMeta(e.review_status).label} /></td>
                <td className="max-w-[260px] p-2 text-xs">{e.quote_text ? `“${e.quote_text.slice(0, 120)}”` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {edges.length > 60 && <p className="mt-2 text-xs text-[var(--ink-secondary)]">Showing the first 60 relationships — narrow the filters to see the rest.</p>}
    </div>
  );
}

function DetailPanel({ detail, sel, caseId, onReview, onExpand, onClose }: {
  detail: { node?: GraphNode; edge?: GraphEdge; related: GraphNode[]; relEdges: GraphEdge[] } | null;
  sel: Sel; caseId: string;
  onReview: (action: "accept" | "reject" | "needs_clarification" | "correct", note?: string, correctedLabel?: string) => void;
  onExpand: (id: string) => void; onClose: () => void;
}) {
  if (!detail || !sel) {
    return (
      <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4 text-sm text-[var(--ink-secondary)]">
        <p className="font-medium text-[var(--ink-primary)]">Details</p>
        <p className="mt-1">Select a node or relationship to inspect its provenance, confidence and review state.</p>
      </aside>
    );
  }
  const n = detail.node;
  const e = detail.edge;
  const prov = e?.provenance ?? {};
  const href = n ? docHref(caseId, n.document_id, n.page_number) : docHref(caseId, e?.document_id ?? null, e?.page_number ?? null);
  return (
    <aside aria-label="Details" className="lg:sticky lg:top-4 lg:self-start rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">{n ? nodeMeta(n.node_type).label : edgeMeta(e?.edge_type ?? "").label}</p>
        <button className="text-xs underline" onClick={onClose}>Close</button>
      </div>
      <p className="mt-1 font-medium leading-6">{n ? n.label : edgeMeta(e?.edge_type ?? "").label}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Tone tone={originMeta(n?.origin ?? e?.origin ?? "").tone} label={originMeta(n?.origin ?? e?.origin ?? "").label} />
        <Tone tone={reviewTone(n?.review_status ?? e?.review_status ?? "")} label={reviewMeta(n?.review_status ?? e?.review_status ?? "").label} />
        {n?.epistemic && <Tone tone="var(--ink-secondary)" label={n.epistemic.toLowerCase().replaceAll("_", " ")} />}
      </div>
      <dl className="mt-3 grid gap-1.5 text-sm">
        <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Confidence</dt><dd className="font-mono">{Math.round(((n?.confidence ?? e?.confidence) ?? 0) * 100)}%</dd></div>
        {(n?.document_name || e?.document_name) && (
          <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Source</dt><dd className="text-right font-mono text-xs">{n?.document_name ?? e?.document_name} · p.{n?.page_number ?? e?.page_number ?? "—"}</dd></div>
        )}
        {(n?.extraction_run_id) && <div className="flex justify-between gap-2"><dt className="text-[var(--ink-secondary)]">Extraction run</dt><dd className="text-right font-mono text-xs">{n.extraction_run_id.slice(0, 8)}</dd></div>}
      </dl>
      {(n?.quote_text || e?.quote_text) && (
        <blockquote className="mt-3 border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-2 text-sm">“{(n?.quote_text || e?.quote_text || "").slice(0, 500)}”</blockquote>
      )}
      {href && <p className="mt-2 text-sm"><Link className="underline" href={href}>Open source document at page {(n?.page_number ?? e?.page_number) ?? 1}</Link></p>}
      {e && Boolean(prov.statement_a || prov.statement_b) && (
        <div className="mt-3 grid gap-2 text-sm">
          <blockquote className="border-l-2 border-[var(--line-default)] pl-2 text-[13px]">“{String(prov.statement_a).slice(0, 300)}”</blockquote>
          <blockquote className="border-l-2 border-[var(--line-default)] pl-2 text-[13px]">“{String(prov.statement_b).slice(0, 300)}”</blockquote>
          {prov.reason ? <p className="text-xs text-[var(--ink-secondary)]">{String(prov.reason)}</p> : null}
        </div>
      )}
      {e?.edge_type === "CONTRADICTS_CANDIDATE" && (
        <p className="mt-2 text-xs font-medium" style={{ color: "var(--status-contradicted)" }}>Potential contradiction — requires human review. Neither statement is marked false.</p>
      )}
      {e?.edge_type === "POSSIBLE_MATCH" && (
        <p className="mt-2 text-xs font-medium" style={{ color: "var(--accent-copper-ink)" }}>Possible match — kept as separate nodes. Merge only after human review of the sources.</p>
      )}
      {n && detail.related.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-medium uppercase tracking-widest text-[var(--ink-secondary)]">Related ({detail.related.length})</p>
          <ul className="mt-1 grid gap-1 text-sm">
            {detail.related.slice(0, 8).map((r) => <li key={r.id} className="truncate">· {r.label} <span className="font-mono text-xs text-[var(--ink-secondary)]">{nodeMeta(r.node_type).label}</span></li>)}
          </ul>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => onReview("accept")}>Accept</Button>
        <Button variant="ghost" onClick={() => onReview("reject")}>Reject</Button>
        <Button variant="ghost" onClick={() => onReview("needs_clarification")}>Needs clarification</Button>
        {n && <Button variant="ghost" onClick={() => { const v = window.prompt("Corrected label for this node (the original is preserved):", n.label); if (v && v.trim()) onReview("correct", "", v.trim()); }}>Correct label</Button>}
        {n && <Button variant="ghost" onClick={() => onExpand(n.id)}>Expand</Button>}
      </div>
      {(n?.reviewer_note || e?.reviewer_note) && <p className="mt-2 text-xs text-[var(--ink-secondary)]">Reviewer note: {n?.reviewer_note || e?.reviewer_note}</p>}
    </aside>
  );
}
