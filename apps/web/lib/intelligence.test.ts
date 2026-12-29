import { describe, expect, it } from "vitest";
import { CORRECTABLE_FIELDS, epistemicMeta, formatValue, INTEL_KINDS, kindLabel, reviewMeta } from "./intelligence";

describe("intelligence metadata", () => {
  it("covers every backend kind exactly once", () => {
    const slugs = INTEL_KINDS.map((k) => k.slug);
    expect(new Set(slugs).size).toBe(INTEL_KINDS.length);
    for (const s of ["entities", "facts", "claims", "events", "legal-references", "evidence", "financials", "contradictions", "classifications"])
      expect(slugs).toContain(s);
  });
  it("labels every epistemic state distinctly, never as established fact", () => {
    const labels = ["ALLEGATION", "ADMISSION", "DENIAL", "DOCUMENTARY_STATEMENT", "DISPUTED", "AI_INFERENCE", "UNKNOWN"].map((c) => epistemicMeta(c).label);
    expect(new Set(labels).size).toBe(7);
    expect(labels.join(" ").toLowerCase()).not.toContain("established");
    expect(labels.join(" ").toLowerCase()).not.toContain("proven");
  });
  it("labels every review state", () => {
    for (const s of ["PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION"])
      expect(reviewMeta(s).label).not.toBe(s);
  });
  it("never offers id or provenance columns for correction", () => {
    for (const fields of Object.values(CORRECTABLE_FIELDS))
      for (const f of ["id", "document_id", "extraction_run_id", "quote_text", "page_number"])
        expect(fields).not.toContain(f);
  });
  it("resolves kind labels and formats values", () => {
    expect(kindLabel("facts")).toBe("Facts");
    expect(kindLabel("nope")).toBe("nope");
    expect(formatValue(null)).toBe("—");
    expect(formatValue(["a", "b"])).toBe("a, b");
    expect(formatValue("x".repeat(300))).toMatch(/…$/);
  });
});
