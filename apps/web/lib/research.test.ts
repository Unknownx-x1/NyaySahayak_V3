import { describe, expect, it } from "vitest";
import { DISCLAIMER, authorityLabel, hasFixtureWarning, matchSummary } from "./research";

describe("research helpers", () => {
  it("disclaimer requires verification and denies definitive advice", () => {
    expect(DISCLAIMER).toMatch(/verify/i);
    expect(DISCLAIMER).not.toMatch(/definitive legal advice/);
  });
  it("flags fixtures without inventing authority", () => {
    expect(hasFixtureWarning({ is_fixture: true })).toBe(true);
    expect(hasFixtureWarning({ is_fixture: false })).toBe(false);
    expect(hasFixtureWarning({})).toBe(false);
  });
  it("labels authority kinds without ratings", () => {
    expect(authorityLabel("judgment", "Sharma")).toBe("Judgment — Sharma");
    expect(authorityLabel("provision", "IPC s.420")).toBe("Provision — IPC s.420");
    expect(authorityLabel("judgment", "X")).not.toMatch(/%/);
  });
  it("explains retrieval without relevance percentages", () => {
    expect(matchSummary(["citation match"])).toBe("Why matched: citation match");
    expect(matchSummary([])).toBe("No match explanation.");
    expect(matchSummary(undefined)).not.toMatch(/%/);
  });
});
