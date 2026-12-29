// Citation Lab client. Server data is the source of truth; no verification
// outcomes, scores, or percentages are ever synthesized here.
import { api } from "./api";

export type CitationCheck = {
  id: string; organization_id: string; case_id: string | null;
  source_kind: string; authority_kind: string; overall_status: string;
  review_status: string; fixture_backed: boolean; version_number: number;
  submitted_text: string; created_at: string | null; updated_at: string | null;
};

export type DimensionResult = {
  id: string; item_id: string | null; dimension: string; outcome: string;
  explanation: string; evidence: Record<string, unknown>;
  confidence: number | null; method: string; provider: string;
  review_status: string; verified_at: string | null;
};

export type CheckItem = {
  id: string; item_index: number; char_start: number | null;
  char_end: number | null; page_number: number | null;
  submitted_quote: string; parsed: Record<string, unknown>;
  authority_kind: string; authority_id: string | null;
  overall_status: string; review_status: string;
  dimensions: DimensionResult[];
  mismatches: { field: string; supplied: string; retrieved: string; kind: string; dimension: string }[];
  assessment: {
    assessment: string; reasoning: string;
    supporting_passages: { paragraph_id: string; para_number: string | null; quote: string }[];
    contradicting_passages: { paragraph_id: string; para_number: string | null; quote: string }[];
    qualifications: string[]; origin_label: string;
    confidence: number | null; method: string;
  } | null;
};

export const DIMENSIONS = [
  "EXISTENCE", "IDENTITY", "SOURCE", "QUOTATION", "PROPOSITION", "TRACEABILITY",
] as const;

export const CITATION_DISCLAIMER =
  "Citation verification is an assistance tool. A VERIFIED result means the citation resolved to the stated authority in the available sources — it does not mean the legal argument will succeed.";

const OVERALL_TONE: Record<string, string> = {
  VERIFIED: "verified",
  VERIFIED_WITH_LIMITATIONS: "verified-limited",
  PARTIALLY_VERIFIED: "partial",
  FAILED_VERIFICATION: "contradicted",
  AMBIGUOUS: "unclear",
  INSUFFICIENT_SOURCE: "unclear",
  PENDING_REVIEW: "pending",
  SOURCE_UNAVAILABLE: "unavailable",
};

const DIMENSION_TONE: Record<string, string> = {
  // existence
  AMBIGUOUS: "unclear",
  NOT_FOUND: "contradicted",
  // identity
  MATCHED: "verified",
  MISMATCH_FOUND: "contradicted",
  NOT_EVALUATED: "pending",
  // source
  AUTHORITATIVE: "verified",
  SECONDARY_SOURCE: "partial",
  FIXTURE_LABELLED: "verified-limited",
  UNVERIFIED_SOURCE: "unclear",
  SOURCE_UNAVAILABLE: "unavailable",
  // quotation
  EXACT_MATCH: "verified",
  PARTIAL_MATCH: "partial",
  MISMATCH: "contradicted",
  UNABLE_TO_VERIFY: "unclear",
  NOT_APPLICABLE: "pending",
  // proposition
  SUPPORTS: "verified",
  PARTIALLY_SUPPORTS: "partial",
  DOES_NOT_SUPPORT: "contradicted",
  CONTRADICTS: "contradicted",
  CONTEXT_DEPENDENT: "partial",
  INSUFFICIENT_SOURCE: "unclear",
  REQUIRES_HUMAN_REVIEW: "pending",
  // traceability
  FULLY_TRACEABLE: "verified",
  PARTIALLY_TRACEABLE: "partial",
  SOURCE_LINK_ONLY: "partial",
  NOT_TRACEABLE: "contradicted",
};

export function overallTone(status: string): string {
  return OVERALL_TONE[status] ?? "pending";
}

export function dimensionTone(outcome: string): string {
  return DIMENSION_TONE[outcome] ?? "pending";
}

export function isFailureStatus(status: string): boolean {
  return status === "FAILED_VERIFICATION";
}

export function isFixtureOutcome(outcome: string): boolean {
  return outcome === "FIXTURE_LABELLED";
}

export async function createCheck(body: Record<string, unknown>) {
  return api<{ check: CitationCheck; run: { overall_status: string; version: number; items: number }; disclaimer: string }>(
    "/citations/checks", { method: "POST", body: JSON.stringify(body) });
}
export async function parseText(text: string) {
  return api<{ total: number; citations: { kind: string; matched_text: string; char_start: number; char_end: number; parsed: Record<string, unknown> }[]; original_preserved: boolean }>(
    "/citations/parse", { method: "POST", body: JSON.stringify({ text }) });
}
export async function checkFromText(body: Record<string, unknown>) {
  return api<{ check: CitationCheck; run: { overall_status: string; version: number; items: number }; extracted: unknown[]; disclaimer: string }>(
    "/citations/checks/from-text", { method: "POST", body: JSON.stringify(body) });
}
export async function checkFromDocument(case_id: string, document_id: string) {
  return api<{ check: CitationCheck; run: { overall_status: string; version: number; items: number }; document: { id: string; name: string }; disclaimer: string }>(
    "/citations/checks/from-document", { method: "POST", body: JSON.stringify({ case_id, document_id }) });
}
export async function checkFromReport(report_id: string) {
  return api<{ check: CitationCheck; run: { overall_status: string; version: number; items: number }; disclaimer: string }>(
    "/citations/checks/from-report", { method: "POST", body: JSON.stringify({ report_id }) });
}
export async function listChecks(params: Record<string, string> = {}) {
  const q = new URLSearchParams(params).toString();
  return api<{ total: number; page: number; per_page: number; counts: Record<string, number>; pending_reviews: number; source_unavailable: number; checks: CitationCheck[]; note: string }>(
    `/citations/checks?${q}`);
}
export async function caseChecks(caseId: string) {
  return api<{ total: number; checks: CitationCheck[] }>(`/cases/${caseId}/citations`);
}
export async function getCheck(id: string) {
  return api<{ check: CitationCheck; submitted: { text: string; parsed: Record<string, unknown>; proposition: string; quotation: string }; snapshots: Record<string, unknown>; items: CheckItem[]; check_level_dimensions: DimensionResult[]; versions_total: number; disclaimer: string }>(
    `/citations/checks/${id}`);
}
export async function rerunCheck(id: string, dimensions: string[]) {
  return api<{ check: CitationCheck; run: { overall_status: string; version: number; items: number } }>(
    `/citations/checks/${id}/rerun`, { method: "POST", body: JSON.stringify({ dimensions }) });
}
export async function reviewCheck(id: string, body: Record<string, unknown>) {
  return api<{ decision: { id: string; action: string }; check: CitationCheck }>(
    `/citations/checks/${id}/review`, { method: "POST", body: JSON.stringify(body) });
}
export async function reviewHistory(id: string) {
  return api<{ check_id: string; total: number; decisions: { id: string; item_id: string | null; action: string; dimension: string | null; note: string; corrected_citation: Record<string, unknown>; reviewer_id: string | null; created_at: string | null }[]; automated_results_preserved: boolean }>(
    `/citations/checks/${id}/reviews`);
}
export async function versionHistory(id: string) {
  return api<{ check_id: string; current_version: number; versions: { version_number: number; overall_status: string; trigger: string; results_snapshot: Record<string, unknown>; created_at: string | null }[] }>(
    `/citations/checks/${id}/versions`);
}
export async function linkCheck(id: string, case_id: string | null) {
  return api<{ check: CitationCheck }>(
    `/citations/checks/${id}/link`, { method: "PATCH", body: JSON.stringify({ case_id }) });
}
export async function saveCheckAuthority(id: string, case_id: string, item_id?: string) {
  return api<{ saved: unknown; duplicate: boolean; check_status: string; note_warning: string }>(
    `/citations/checks/${id}/save-authority`, { method: "POST", body: JSON.stringify({ case_id, item_id }) });
}
export async function getCandidates(id: string) {
  return api<{ check_id: string; items: { item_id: string; status: string; selected: Record<string, unknown> | null; candidates: Record<string, unknown>[] }[]; note: string }>(
    `/citations/checks/${id}/candidates`);
}
