import { describe, expect, it } from "vitest";
import {
  AGENT_ROLES, ARENA_DISCLAIMER, containsOutcomeClaim, isUnusable,
  REPORT_SECTIONS, roleLabel, simTypeLabel, statusTone,
} from "./arena";

describe("courtroom arena helpers", () => {
  it("covers four simulated agents plus user and system labels", () => {
    expect(AGENT_ROLES).toEqual([
      "opposing_counsel", "bench_judge", "redteam_critic", "courtroom_coach",
    ]);
    for (const r of [...AGENT_ROLES, "user", "system"]) {
      expect(roleLabel(r)).toMatch(/\(simulated\)|You|Arena/);
    }
  });
  it("labels agent identities as simulated, never as real counsel", () => {
    expect(roleLabel("opposing_counsel")).toMatch(/simulated/);
    expect(roleLabel("bench_judge")).not.toMatch(/Hon|Justice/);
  });
  it("keeps failures visible and never invents a completed agent", () => {
    expect(statusTone("COMPLETED")).toBe("verified");
    expect(statusTone("FAILED")).toBe("contradicted");
    expect(statusTone("TIMED_OUT")).toBe("contradicted");
    expect(isUnusable("FAILED")).toBe(true);
    expect(isUnusable("TIMED_OUT")).toBe(true);
    expect(isUnusable("COMPLETED")).toBe(false);
  });
  it("report preserves all sixteen preparation sections plus provenance", () => {
    expect(REPORT_SECTIONS).toHaveLength(17);
    for (const s of ["opposing_challenges", "evidence_gaps", "citation_concerns", "hearing_checklist", "provenance_split"]) {
      expect(REPORT_SECTIONS).toContain(s);
    }
  });
  it("rejects outcome-prediction language", () => {
    expect(containsOutcomeClaim("You have a 70% chance of winning.")).toBe(true);
    expect(containsOutcomeClaim("Prepare a response to the limitation question.")).toBe(false);
  });
  it("disclaimer denies judicial prediction", () => {
    expect(ARENA_DISCLAIMER).toMatch(/not a judicial outcome/);
  });
  it("labels simulation types without legal-advice framing", () => {
    expect(simTypeLabel("cross_exam")).toBe("Cross-examination prep");
    expect(simTypeLabel("mystery")).toBe("mystery");
  });
});
