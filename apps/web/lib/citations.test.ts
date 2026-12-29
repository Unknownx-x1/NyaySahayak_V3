import { describe, expect, it } from "vitest";
import { CITATION_DISCLAIMER, DIMENSIONS, dimensionTone, isFailureStatus, isFixtureOutcome, overallTone } from "./citations";

describe("citation lab helpers", () => {
  it("covers six dimensions, no score math", () => {
    expect(DIMENSIONS).toEqual(["EXISTENCE", "IDENTITY", "SOURCE", "QUOTATION", "PROPOSITION", "TRACEABILITY"]);
  });
  it("maps overall statuses without percentages", () => {
    expect(overallTone("VERIFIED")).toBe("verified");
    expect(overallTone("FAILED_VERIFICATION")).toBe("contradicted");
    expect(overallTone("SOMETHING_NEW")).toBe("pending");
    expect(overallTone("VERIFIED")).not.toMatch(/%/);
  });
  it("keeps failures visible, never behind a green badge", () => {
    expect(isFailureStatus("FAILED_VERIFICATION")).toBe(true);
    expect(isFailureStatus("PARTIALLY_VERIFIED")).toBe(false);
    expect(isFailureStatus("VERIFIED")).toBe(false);
    expect(dimensionTone("MISMATCH")).toBe("contradicted");
    expect(dimensionTone("DOES_NOT_SUPPORT")).toBe("contradicted");
    expect(dimensionTone("EXACT_MATCH")).toBe("verified");
  });
  it("flags fixtures without presenting them as authorities", () => {
    expect(isFixtureOutcome("FIXTURE_LABELLED")).toBe(true);
    expect(isFixtureOutcome("AUTHORITATIVE")).toBe(false);
    expect(dimensionTone("FIXTURE_LABELLED")).toBe("verified-limited");
  });
  it("disclaimer denies success prediction", () => {
    expect(CITATION_DISCLAIMER).toMatch(/does not mean the legal argument will succeed/);
  });
});
