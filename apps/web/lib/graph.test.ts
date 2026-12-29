import { describe, expect, it } from "vitest";
import {
  docHref,
  edgeMeta,
  EDGE_TYPES,
  layoutGraph,
  nodeMeta,
  NODE_TYPES,
  originMeta,
  statusTone,
  type GraphNode,
} from "./graph";

function node(over: Partial<GraphNode> & { id: string; node_type: string }): GraphNode {
  return {
    version_id: "v1", node_key: `k-${over.id}`, label: over.id,
    source_kind: "fact", source_id: "s1", document_id: "d1", document_name: "plaint.txt",
    page_number: 1, quote_text: "q", extraction_run_id: "r1", origin: "EXPLICIT",
    confidence: 0.7, review_status: "PENDING_REVIEW", reviewed_by: null,
    reviewed_at: null, reviewer_note: "", epistemic: "", meta: {}, created_at: null,
    ...over,
  };
}

describe("graph metadata", () => {
  it("labels every node and edge type", () => {
    for (const t of NODE_TYPES) expect(nodeMeta(t).label).not.toBe(t);
    for (const t of EDGE_TYPES) expect(edgeMeta(t).label).not.toBe(t);
  });
  it("marks inferred relationships as dashed and explicit ones solid", () => {
    expect(edgeMeta("CONTRADICTS_CANDIDATE").dashed).toBe(true);
    expect(edgeMeta("POSSIBLE_MATCH").dashed).toBe(true);
    expect(edgeMeta("ALLEGES").dashed).toBe(false);
    expect(originMeta("AI_INFERRED").label).toMatch(/infer/i);
    expect(originMeta("EXPLICIT").label).toMatch(/explicit/i);
  });
  it("tones statuses distinctly", () => {
    const tones = ["CURRENT", "STALE", "GENERATING", "FAILED"].map(statusTone);
    expect(new Set(tones).size).toBe(4);
  });
  it("builds document deep links with page fallback", () => {
    expect(docHref("c", "d", 3)).toBe("/cases/c/documents/d?page=3");
    expect(docHref("c", "d", null)).toBe("/cases/c/documents/d?page=1");
    expect(docHref("c", null, 1)).toBeNull();
  });
});

describe("layoutGraph", () => {
  it("is deterministic regardless of input order", () => {
    const a = node({ id: "a", node_type: "FACT", node_key: "k-a" });
    const b = node({ id: "b", node_type: "PERSON", node_key: "k-b" });
    const c = node({ id: "c", node_type: "FACT", node_key: "k-c" });
    const first = layoutGraph([a, b, c]);
    const second = layoutGraph([c, a, b]);
    expect(second).toEqual(first);
  });
  it("groups one column per node type in canonical order", () => {
    const placed = layoutGraph([
      node({ id: "f", node_type: "FACT", node_key: "k-f" }),
      node({ id: "p", node_type: "PERSON", node_key: "k-p" }),
      node({ id: "d", node_type: "DOCUMENT", node_key: "k-d" }),
    ]);
    const xs = new Map(placed.map((p) => [p.node.node_type, p.x] as const));
    expect(xs.get("PERSON")).toBeLessThan(xs.get("FACT") ?? Number.POSITIVE_INFINITY);
    expect(xs.get("FACT")).toBeLessThan(xs.get("DOCUMENT") ?? Number.POSITIVE_INFINITY);
    expect(xs.has("PERSON") && xs.has("FACT") && xs.has("DOCUMENT")).toBe(true);
  });
  it("never overlaps rows within a column", () => {
    const placed = layoutGraph(
      Array.from({ length: 5 }, (_, i) => node({ id: `f${i}`, node_type: "FACT", node_key: `k-${i}` })),
    );
    const ys = placed.map((p) => p.y).sort((x, y) => x - y);
    for (let i = 1; i < ys.length; i++) expect((ys[i] ?? 0) - (ys[i - 1] ?? 0)).toBeGreaterThanOrEqual(48);
  });
});
