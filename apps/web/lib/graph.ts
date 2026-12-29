// Master Case Graph client helpers. Server data is source of truth; these map
// codes to UI and compute the deterministic canvas layout.
import { api } from "./api";

export const NODE_TYPES = [
  "PERSON",
  "ORGANIZATION",
  "FACT",
  "CLAIM",
  "EVENT",
  "DOCUMENT",
  "EVIDENCE",
  "LEGAL_REFERENCE",
  "FINANCIAL_RECORD",
] as const;

export const EDGE_TYPES = [
  "INVOLVES",
  "ALLEGES",
  "ADMITS",
  "DENIES",
  "CLAIMED_BY",
  "FILED_BY",
  "MENTIONED_IN",
  "REFERS_TO",
  "PARTICIPATED_IN",
  "OCCURRED_ON",
  "SUPPORTS",
  "RELATES_TO",
  "ATTACHED_TO",
  "CONTAINS",
  "CITES",
  "CONTRADICTS_CANDIDATE",
  "POSSIBLE_MATCH",
] as const;

export type GraphVersion = {
  id: string; case_id: string; version_number: number; status: string; stale: boolean;
  run_ids: string[]; document_ids: string[]; node_count: number; edge_count: number;
  stats: Record<string, unknown>; error_message: string;
  created_at: string | null; updated_at: string | null;
};

export type GraphNode = {
  id: string; version_id: string; node_type: string; node_key: string; label: string;
  source_kind: string; source_id: string; document_id: string | null; document_name: string;
  page_number: number | null; quote_text: string; extraction_run_id: string; origin: string;
  confidence: number; review_status: string; reviewed_by: string | null;
  reviewed_at: string | null; reviewer_note: string; epistemic: string;
  meta: Record<string, unknown>; created_at: string | null;
};

export type GraphEdge = {
  id: string; version_id: string; edge_type: string; edge_key: string;
  source_node_id: string; target_node_id: string; origin: string; confidence: number;
  review_status: string; reviewed_by: string | null; reviewed_at: string | null;
  reviewer_note: string; document_id: string | null; document_name: string;
  page_number: number | null; quote_text: string;
  provenance: Record<string, unknown>; created_at: string | null;
};

export type GraphOverview = {
  version: GraphVersion | null; stale: boolean; versions_total: number;
  type_counts: Record<string, number>;
  documents: { id: string; name: string }[];
  hint: string;
};

export const NODE_META: Record<string, { label: string; shape: string; fill: string }> = {
  PERSON: { label: "Person", shape: "circle", fill: "var(--surface-raised)" },
  ORGANIZATION: { label: "Organization", shape: "square", fill: "var(--surface-raised)" },
  FACT: { label: "Fact", shape: "rect", fill: "var(--surface-raised)" },
  CLAIM: { label: "Claim", shape: "rect-claim", fill: "var(--surface-raised)" },
  EVENT: { label: "Event", shape: "pill", fill: "var(--surface-raised)" },
  DOCUMENT: { label: "Document", shape: "doc", fill: "var(--surface-sunken)" },
  EVIDENCE: { label: "Evidence", shape: "diamond", fill: "var(--surface-raised)" },
  LEGAL_REFERENCE: { label: "Legal reference", shape: "book", fill: "var(--surface-raised)" },
  FINANCIAL_RECORD: { label: "Financial record", shape: "circle", fill: "var(--surface-sunken)" },
};

export const EDGE_META: Record<string, { label: string; dashed: boolean; tone: string }> = {
  INVOLVES: { label: "Involves", dashed: false, tone: "var(--ink-secondary)" },
  ALLEGES: { label: "Alleges", dashed: false, tone: "var(--status-disputed)" },
  ADMITS: { label: "Admits", dashed: false, tone: "var(--accent-primary)" },
  DENIES: { label: "Denies", dashed: false, tone: "var(--status-contradicted)" },
  CLAIMED_BY: { label: "Claimed by", dashed: false, tone: "var(--ink-secondary)" },
  FILED_BY: { label: "Filed by", dashed: false, tone: "var(--ink-secondary)" },
  MENTIONED_IN: { label: "Mentioned in", dashed: false, tone: "var(--ink-secondary)" },
  REFERS_TO: { label: "Refers to", dashed: false, tone: "var(--ink-secondary)" },
  PARTICIPATED_IN: { label: "Participated in", dashed: false, tone: "var(--ink-secondary)" },
  OCCURRED_ON: { label: "Occurred on", dashed: false, tone: "var(--ink-secondary)" },
  SUPPORTS: { label: "Supports", dashed: false, tone: "var(--status-verified)" },
  RELATES_TO: { label: "Relates to", dashed: true, tone: "var(--ink-secondary)" },
  ATTACHED_TO: { label: "Attached to", dashed: false, tone: "var(--ink-secondary)" },
  CONTAINS: { label: "Contains", dashed: false, tone: "var(--ink-secondary)" },
  CITES: { label: "Cites", dashed: false, tone: "var(--accent-copper-ink)" },
  CONTRADICTS_CANDIDATE: { label: "Potential contradiction", dashed: true, tone: "var(--status-contradicted)" },
  POSSIBLE_MATCH: { label: "Possible match", dashed: true, tone: "var(--accent-copper-ink)" },
};

export const ORIGIN_META: Record<string, { label: string; tone: string }> = {
  EXPLICIT: { label: "Explicit in source", tone: "var(--ink-secondary)" },
  AI_INFERRED: { label: "AI-inferred", tone: "var(--accent-copper-ink)" },
};

export function nodeMeta(t: string) {
  return NODE_META[t] ?? { label: t, shape: "rect", fill: "var(--surface-raised)" };
}
export function edgeMeta(t: string) {
  return EDGE_META[t] ?? { label: t, dashed: true, tone: "var(--ink-secondary)" };
}
export function originMeta(o: string) {
  return ORIGIN_META[o] ?? { label: o, tone: "var(--ink-secondary)" };
}

export function statusTone(status: string): string {
  if (status === "CURRENT") return "var(--status-verified)";
  if (status === "STALE") return "var(--status-disputed)";
  if (status === "GENERATING") return "var(--accent-primary)";
  if (status === "FAILED") return "var(--status-contradicted)";
  return "var(--ink-secondary)";
}

export function docHref(caseId: string, documentId: string | null, page: number | null) {
  if (!documentId) return null;
  return `/cases/${caseId}/documents/${documentId}?page=${page ?? 1}`;
}

/** Deterministic column layout: one column per node type, rows sorted by key.
 *  Pure function of the node list, so the canvas never rearranges between visits. */
export type Placed = { node: GraphNode; x: number; y: number; w: number; h: number };
export function layoutGraph(nodes: GraphNode[]): Placed[] {
  const COL_W = 240;
  const ROW_H = 64;
  const PAD = 24;
  const byType = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    const list = byType.get(n.node_type) ?? [];
    list.push(n);
    byType.set(n.node_type, list);
  }
  const cols = [...byType.keys()].sort(
    (a, b) => NODE_TYPES.indexOf(a as (typeof NODE_TYPES)[number]) - NODE_TYPES.indexOf(b as (typeof NODE_TYPES)[number]),
  );
  const out: Placed[] = [];
  cols.forEach((t, ci) => {
    const list = [...(byType.get(t) ?? [])].sort((a, b) => a.node_key.localeCompare(b.node_key));
    list.forEach((n, ri) => {
      out.push({ node: n, x: PAD + ci * COL_W, y: PAD + ri * ROW_H, w: COL_W - 16, h: ROW_H - 16 });
    });
  });
  return out;
}

export async function getOverview(caseId: string) {
  return api<GraphOverview>(`/cases/${caseId}/graph`);
}
export async function listVersions(caseId: string) {
  return api<{ versions: GraphVersion[]; total: number }>(`/cases/${caseId}/graph/versions`);
}
export async function listNodes(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "200", ...params });
  return api<{ version: GraphVersion; total: number; nodes: GraphNode[] }>(
    `/cases/${caseId}/graph/nodes?${q}`,
  );
}
export async function listEdges(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "200", ...params });
  return api<{ version: GraphVersion; total: number; edges: GraphEdge[] }>(
    `/cases/${caseId}/graph/edges?${q}`,
  );
}
export async function getNeighborhood(caseId: string, nodeId: string, depth = 1) {
  return api<{ root: GraphNode; nodes: GraphNode[]; edges: GraphEdge[]; depth: number; version: GraphVersion }>(
    `/cases/${caseId}/graph/nodes/${nodeId}/neighborhood?depth=${depth}&limit=100`,
  );
}
export async function regenerateGraph(caseId: string, reason = "") {
  return api<{ version: GraphVersion | null; queued: boolean; reused?: boolean; hint?: string }>(
    `/cases/${caseId}/graph/regenerate`, { method: "POST", body: JSON.stringify({ reason }) },
  );
}
export async function reviewNode(caseId: string, nodeId: string, action: string, note = "", correctedLabel = "") {
  return api<{ node: GraphNode }>(`/cases/${caseId}/graph/nodes/${nodeId}`, {
    method: "PATCH",
    body: JSON.stringify({ action, note, corrected_label: correctedLabel }),
  });
}
export async function reviewEdge(caseId: string, edgeId: string, action: string, note = "") {
  return api<{ edge: GraphEdge }>(`/cases/${caseId}/graph/edges/${edgeId}`, {
    method: "PATCH",
    body: JSON.stringify({ action, note }),
  });
}
