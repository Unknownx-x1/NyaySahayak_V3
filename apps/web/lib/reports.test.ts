import { describe, expect, it } from "vitest";
import {
  REPORT_DISCLAIMER, defaultConfig, isTerminal, reportTypeLabel,
  versionStatusTone,
} from "./reports";

describe("case preparation reports helpers", () => {
  it("labels report types without legal-advice framing", () => {
    expect(reportTypeLabel("full_preparation")).toBe("Full case preparation");
    expect(reportTypeLabel("arena_only")).toBe("Courtroom preparation report");
    expect(reportTypeLabel("mystery")).toBe("mystery");
  });
  it("keeps generation states visible, never a score", () => {
    expect(versionStatusTone("COMPLETED")).toBe("verified");
    expect(versionStatusTone("FAILED")).toBe("contradicted");
    expect(versionStatusTone("QUEUED")).toBe("pending");
    expect(versionStatusTone("COMPLETED")).not.toMatch(/%/);
    expect(isTerminal("COMPLETED")).toBe(true);
    expect(isTerminal("FAILED")).toBe(true);
    expect(isTerminal("GENERATING")).toBe(false);
  });
  it("builds a safe default config", () => {
    const cfg = defaultConfig("evidence_only", ["claims", "timeline"]);
    expect(cfg.sections).toEqual(["claims", "timeline"]);
    expect(cfg.include_unreviewed).toBe(false);
    expect(cfg.source_detail).toBe("standard");
  });
  it("disclaimer demands verification, denies prediction", () => {
    expect(REPORT_DISCLAIMER).toMatch(/before reliance/);
  });
});
