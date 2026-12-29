import { describe, expect, it } from "vitest";
import { bucketLabel, dateStatusMeta, precisionLabel, sortEntries, type TimelineEntry } from "./timeline";

function entry(over: Partial<TimelineEntry> & { entry_key: string }): TimelineEntry {
  return {
    id: over.entry_key, version_id: "v1", event_id: "e1", description: "d",
    event_category: "filing", date_as_written: "", normalized_date: null,
    date_precision: "unknown", date_status: "UNDATED", sort_key: "~~~~",
    document_date: null, document_id: null, document_name: "", page_number: null,
    quote_text: "", extraction_run_id: "", entities: [], related_claim_ids: [],
    related_evidence_ids: [], origin: "EXPLICIT", confidence: 0.5,
    review_status: "PENDING_REVIEW", reviewed_by: null, reviewed_at: null,
    reviewer_note: "", conflict_group_id: null, graph_node_key: "",
    provenance: {}, created_at: null, ...over,
  };
}

describe("timeline metadata", () => {
  it("tones date statuses distinctly with copper for approximate", () => {
    const tones = ["EXACT", "APPROXIMATE", "UNCERTAIN", "UNDATED"].map((s) => dateStatusMeta(s).tone);
    expect(new Set(tones).size).toBe(4);
    expect(dateStatusMeta("APPROXIMATE").tone).toContain("copper");
  });
  it("labels precisions without inventing exactness", () => {
    expect(precisionLabel("exact")).toMatch(/exact/i);
    expect(precisionLabel("relative")).toMatch(/relative/i);
    expect(precisionLabel("unknown")).toMatch(/unknown/i);
  });
});

describe("bucketLabel", () => {
  it("keeps year and month buckets separate from full dates", () => {
    expect(bucketLabel(entry({ entry_key: "a", normalized_date: "2021", date_precision: "year" }))).toBe("2021");
    expect(bucketLabel(entry({ entry_key: "b", normalized_date: "2022-03", date_precision: "month" }))).toBe("2022-03");
    expect(bucketLabel(entry({ entry_key: "c", normalized_date: "2024-03-12", date_precision: "exact" }))).toBe("2024-03-12");
  });
  it("keeps relative and undated entries visible with their wording", () => {
    expect(bucketLabel(entry({ entry_key: "a", date_precision: "relative", date_as_written: "last week" }))).toContain("last week");
    expect(bucketLabel(entry({ entry_key: "b", date_status: "UNDATED" }))).toBe("Undated");
  });
});

describe("sortEntries", () => {
  it("orders chronologically with undated last in both directions", () => {
    const rows = [
      entry({ entry_key: "u", sort_key: "~~~~", date_status: "UNDATED" }),
      entry({ entry_key: "c", sort_key: "2024-03-15" }),
      entry({ entry_key: "a", sort_key: "2021-00-00" }),
      entry({ entry_key: "b", sort_key: "2022-03-00" }),
    ];
    expect(sortEntries(rows).map((e) => e.entry_key)).toEqual(["a", "b", "c", "u"]);
    expect(sortEntries(rows, "desc").map((e) => e.entry_key)).toEqual(["u", "c", "b", "a"]);
  });
});
