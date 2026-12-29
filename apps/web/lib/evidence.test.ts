import { describe, expect, it } from "vitest";
import { coverageMeta, evidenceOriginMeta, ORIGINS, relMeta, REL_TYPES } from "./evidence";

describe("evidence metadata", () => {
  it("labels every relationship type without verdict language", () => {
    for (const t of REL_TYPES) {
      const label = relMeta(t).label;
      expect(label).not.toBe(t);
      expect(label.toLowerCase()).not.toMatch(/proves|proven|true|wins|likely to succeed/);
    }
    expect(relMeta("SUPPORTS").label).toMatch(/may support/i);
    expect(relMeta("CHALLENGES").label).toMatch(/may challenge/i);
  });
  it("marks suggestions as dashed and human/explicit items solid", () => {
    expect(relMeta("CONTEXTUAL").dashed).toBe(true);
    expect(relMeta("SUPPORTS").dashed).toBe(false);
    expect(evidenceOriginMeta("AI_SUGGESTED").label).toMatch(/suggest/i);
    expect(evidenceOriginMeta("HUMAN").label).toMatch(/human/i);
  });
  it("covers all origins", () => {
    expect([...ORIGINS].sort()).toEqual(["AI_SUGGESTED", "EXPLICIT", "HUMAN"]);
  });
  it("labels coverage as workflow states, never predictions", () => {
    const labels = ["no_evidence", "awaiting_review", "partial", "supported", "challenged", "conflicting", "insufficient"].map(
      (s) => coverageMeta(s).label,
    );
    expect(new Set(labels).size).toBe(7);
    for (const label of labels) {
      expect(label.toLowerCase()).not.toMatch(/probab|success|win|likelihood|strength/);
    }
  });
});
