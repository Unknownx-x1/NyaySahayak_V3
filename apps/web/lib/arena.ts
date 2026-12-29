// Courtroom Arena client. Server data is the source of truth; this module
// never invents arguments, rulings, ratings, or win probabilities.
import { api } from "./api";

export const ARENA_DISCLAIMER =
  "Simulation — not a judicial outcome. AI-generated arguments and questions do not represent actual judicial views, and no simulated exchange predicts how a real court will rule.";

export const AGENT_ROLES = [
  "opposing_counsel",
  "bench_judge",
  "redteam_critic",
  "courtroom_coach",
] as const;

export type AgentRole = (typeof AGENT_ROLES)[number];

export const ROLE_LABELS: Record<string, string> = {
  opposing_counsel: "Opposing Counsel (simulated)",
  bench_judge: "Bench Judge (simulated)",
  redteam_critic: "Red-Team Critic (simulated)",
  courtroom_coach: "Courtroom Coach (simulated)",
  user: "You",
  system: "Arena",
};

export const SIM_TYPES = [
  "full_case",
  "issue",
  "stress_test",
  "cross_exam",
  "adverse_precedent",
  "evidence_challenge",
  "hearing_prep",
  "statute_challenge",
] as const;

export const SIM_TYPE_LABELS: Record<string, string> = {
  full_case: "Full case",
  issue: "Legal issue",
  stress_test: "Argument stress test",
  cross_exam: "Cross-examination prep",
  adverse_precedent: "Adverse precedent",
  evidence_challenge: "Evidence challenge",
  hearing_prep: "Hearing preparation",
  statute_challenge: "Statutory interpretation challenge",
};

export const REPORT_SECTIONS = [
  "overview",
  "user_position",
  "opposing_challenges",
  "judge_questions",
  "redteam_findings",
  "coach_guidance",
  "strongest_arguments",
  "weak_arguments",
  "evidence_gaps",
  "contradictions",
  "authorities",
  "citation_concerns",
  "unresolved_questions",
  "further_research",
  "client_questions",
  "hearing_checklist",
  "provenance_split",
] as const;

export type Simulation = {
  id: string; organization_id: string; case_id: string;
  sim_type: string; title: string; status: string;
  issues: string[]; progress: Record<string, unknown>;
  error_message: string; context_version: number;
  created_at: string | null; updated_at: string | null;
};

export type AgentState = {
  status: string; turn_kind: string; round: number;
  engine: string; elapsed_ms: number; error: string;
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

export function simTypeLabel(t: string): string {
  return SIM_TYPE_LABELS[t] ?? t;
}

/** Restrained status tone for badges. Failed/unavailable states stay visible. */
export function statusTone(status: string): string {
  switch (status) {
    case "COMPLETED":
      return "verified";
    case "FAILED":
    case "TIMED_OUT":
    case "CANCELLED":
      return "contradicted";
    case "RUNNING":
    case "QUEUED":
      return "pending";
    case "PAUSED":
      return "unclear";
    default:
      return "pending";
  }
}

/** True when an agent run produced nothing usable — shown explicitly, never faked. */
export function isUnusable(status: string): boolean {
  return status === "FAILED" || status === "TIMED_OUT";
}

/** Guards against win-probability language leaking into rendered output. */
export function containsOutcomeClaim(text: string): boolean {
  return /(\d+\s*%|win probability|chance of (winning|success)|will (win|lose|succeed|fail))/i.test(text || "");
}

export async function listCaseSimulations(caseId: string) {
  return api<{ total: number; simulations: Simulation[] }>(
    `/cases/${caseId}/arena`);
}

export async function createSimulation(body: {
  case_id: string; sim_type?: string; title?: string; config?: Record<string, unknown>;
}) {
  return api<{ simulation: Simulation; disclaimer: string }>(
    "/arena/simulations", { method: "POST", body: JSON.stringify(body) });
}

export async function getSimulation(simId: string) {
  return api<{
    simulation: Simulation; config: Record<string, unknown>;
    context_version: number; context_preview: Record<string, unknown>;
    warnings: string[]; disclaimer: string;
  }>(`/arena/simulations/${simId}`);
}

export async function startSimulation(simId: string) {
  return api<{ simulation: Simulation; state: string; disclaimer: string }>(
    `/arena/simulations/${simId}/start`, { method: "POST", body: JSON.stringify({}) });
}

export async function pauseSimulation(simId: string) {
  return api<{ simulation: Simulation }>(
    `/arena/simulations/${simId}/pause`, { method: "POST", body: JSON.stringify({}) });
}

export async function resumeSimulation(simId: string) {
  return api<{ simulation: Simulation; state: string }>(
    `/arena/simulations/${simId}/resume`, { method: "POST", body: JSON.stringify({}) });
}

export async function endSimulation(simId: string) {
  return api<{ simulation: Simulation; report: { version: number; sections: Record<string, unknown>; report_id: string }; disclaimer: string }>(
    `/arena/simulations/${simId}/end`, { method: "POST", body: JSON.stringify({}) });
}

export async function simulationStatus(simId: string) {
  return api<{
    simulation_id: string; status: string;
    progress: Record<string, unknown>; agents: Record<string, AgentState>;
    stages: string[]; disclaimer: string;
  }>(`/arena/simulations/${simId}/status`);
}

export async function agentRuns(simId: string, role = "") {
  const q = role ? `?role=${encodeURIComponent(role)}` : "";
  return api<{ simulation_id: string; runs: { id: string; role: string; round: number; turn_kind: string; status: string; output: Record<string, unknown>; error: string; elapsed_ms: number; engine: string }[] }>(
    `/arena/simulations/${simId}/agents${q}`);
}

export async function listMessages(simId: string) {
  return api<{ simulation_id: string; labels: Record<string, string>; messages: { id: string; role: string; turn: number; text: string; sources: unknown[] }[] }>(
    `/arena/simulations/${simId}/messages`);
}

export async function postMessage(simId: string, target: string, text: string) {
  return api<{ run_id: string; status: string; output: Record<string, unknown>; disclaimer: string }>(
    `/arena/simulations/${simId}/messages`,
    { method: "POST", body: JSON.stringify({ target, text }) });
}

export async function requestReview(simId: string, role: string, prompt: string) {
  return api<{ run_id: string; status: string; output: Record<string, unknown>; engine: string; disclaimer: string }>(
    `/arena/simulations/${simId}/review`,
    { method: "POST", body: JSON.stringify({ role, prompt }) });
}

export async function listFindings(simId: string) {
  return api<{
    simulation_id: string; total: number;
    split: { source_grounded: number; hypothetical: number; needs_review: number };
    findings: { id: string; agent_role: string; category: string; title: string; detail: string; hypothetical: boolean; verification_status: string }[];
  }>(`/arena/simulations/${simId}/findings`);
}

export type ArenaSource = {
  id: string; kind: string; ref_id: string; label: string; locator: string;
  available: boolean; target_type: string; target_id: string;
  authority_kind?: string; authority_id?: string;
};

export function arenaSourceHref(caseId: string, s: ArenaSource): string | null {
  if (!s.available) return null;
  if (s.target_type === "claim") return `/cases/${caseId}/evidence`;
  if (s.target_type === "citation_check") return `/citations/${s.target_id}`;
  if (s.target_type === "research_report" && s.target_id) return `/research/reports/${s.target_id}`;
  if (s.target_type === "saved_authority") {
    if (s.authority_kind === "judgment" && s.authority_id) return `/research/judgments/${s.authority_id}`;
    return `/cases/${caseId}/research`;
  }
  return null;
}

export async function listSources(simId: string) {
  return api<{
    simulation_id: string; total: number; note: string;
    sources: ArenaSource[];
  }>(`/arena/simulations/${simId}/sources`);
}

export async function getReport(simId: string, version = 0) {
  return api<{
    simulation_id: string; report_id: string; version: number;
    sections: Record<string, unknown>; section_order: string[];
    generated_at: string | null; disclaimer: string;
  }>(`/arena/simulations/${simId}/report${version ? `?version=${version}` : ""}`);
}
