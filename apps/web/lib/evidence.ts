// Evidence mapping client helpers. Server data is source of truth; these map
// codes to UI and compute coverage presentation. No legal predictions anywhere.
import { api } from "./api";

export const REL_TYPES = [
  "SUPPORTS",
  "CHALLENGES",
  "CONTRADICTS_CANDIDATE",
  "CONTEXTUAL",
  "NEUTRAL",
  "UNDETERMINED",
] as const;

export const ORIGINS = ["EXPLICIT", "AI_SUGGESTED", "HUMAN"] as const;

export type EvidenceVersion = {
  id: string; case_id: string; version_number: number; status: string; stale: boolean;
  run_ids: string[]; document_ids: string[]; claim_count: number; link_count: number;
  stats: Record<string, unknown>; error_message: string;
  created_at: string | null; updated_at: string | null;
};

export type EvidenceLink = {
  id: string; version_id: string; link_key: string;
  claim_id: string; evidence_ref_id: string; evidence_kind: string;
  relationship_type: string; direction: string; origin: string; confidence: number;
  review_status: string; reviewed_by: string | null;
  reviewed_at: string | null; reviewer_note: string;
  document_id: string | null; document_name: string;
  page_number: number | null; quote_text: string;
  provenance: Record<string, unknown>;
  claim_node_key: string; evidence_node_key: string;
  created_at: string | null;
  claim?: ClaimSnapshot | null;
  evidence?: EvidenceSnapshot | null;
};

export type ClaimSnapshot = {
  id: string; title: string; description: string; claimant: string;
  opposing_party: string; claim_kind: string; relief_requested: string;
  document_id: string | null; page_number: number | null; quote_text: string;
  extraction_run_id: string; confidence: number; review_status: string;
};

export type EvidenceSnapshot = {
  id: string; kind: string; label: string; description: string; evidence_type: string;
  exhibit_ref: string; related_party: string; presence: string;
  payment_status?: string; document_id: string | null; page_number: number | null;
  quote_text: string; extraction_run_id: string; confidence: number; review_status: string;
};

export type ClaimEntry = {
  claim: ClaimSnapshot;
  coverage: string;
  coverage_label: string;
  links: Record<string, EvidenceLink[]>;
  link_total: number;
};

export type EvidenceOverview = {
  version: EvidenceVersion | null; stale: boolean; versions_total: number;
  coverage: Record<string, number>; coverage_labels: Record<string, string>;
  pending_reviews: number; manual_links: number;
  documents: { id: string; name: string }[];
  hint: string;
};

export const REL_META: Record<string, { label: string; dashed: boolean; tone: string }> = {
  SUPPORTS: { label: "May support", dashed: false, tone: "var(--status-verified)" },
  CHALLENGES: { label: "May challenge", dashed: false, tone: "var(--status-disputed)" },
  CONTRADICTS_CANDIDATE: { label: "Potential contradiction", dashed: true, tone: "var(--status-contradicted)" },
  CONTEXTUAL: { label: "Contextual", dashed: true, tone: "var(--ink-secondary)" },
  NEUTRAL: { label: "Neutral", dashed: true, tone: "var(--ink-secondary)" },
  UNDETERMINED: { label: "Undetermined", dashed: true, tone: "var(--ink-secondary)" },
};

export const EVIDENCE_ORIGIN_META: Record<string, { label: string; tone: string }> = {
  EXPLICIT: { label: "Explicit in source", tone: "var(--ink-secondary)" },
  AI_SUGGESTED: { label: "AI-suggested", tone: "var(--accent-copper-ink)" },
  HUMAN: { label: "Human-identified", tone: "var(--accent-primary)" },
};

export const COVERAGE_META: Record<string, { label: string; tone: string }> = {
  no_evidence: { label: "No identified evidence", tone: "var(--status-missing)" },
  awaiting_review: { label: "Awaiting review", tone: "var(--status-disputed)" },
  partial: { label: "Partially mapped", tone: "var(--ink-secondary)" },
  supported: { label: "Supporting material identified", tone: "var(--status-verified)" },
  challenged: { label: "Potentially challenged", tone: "var(--status-disputed)" },
  conflicting: { label: "Conflicting material", tone: "var(--status-contradicted)" },
  insufficient: { label: "Insufficient information", tone: "var(--ink-secondary)" },
};

export function relMeta(t: string) {
  return REL_META[t] ?? { label: t, dashed: true, tone: "var(--ink-secondary)" };
}
export function evidenceOriginMeta(o: string) {
  return EVIDENCE_ORIGIN_META[o] ?? { label: o, tone: "var(--ink-secondary)" };
}
export function coverageMeta(s: string) {
  return COVERAGE_META[s] ?? { label: s, tone: "var(--ink-secondary)" };
}

export async function getEvidenceOverview(caseId: string) {
  return api<EvidenceOverview>(`/cases/${caseId}/evidence/overview`);
}
export async function listEvidenceVersions(caseId: string) {
  return api<{ versions: EvidenceVersion[]; total: number }>(`/cases/${caseId}/evidence/versions`);
}
export async function getClaimMap(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "20", ...params });
  return api<{ version: EvidenceVersion; total: number; page: number; per_page: number; claims: ClaimEntry[] }>(
    `/cases/${caseId}/evidence/map?${q}`,
  );
}
export async function listLinks(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "50", ...params });
  return api<{ version: EvidenceVersion; total: number; links: EvidenceLink[] }>(
    `/cases/${caseId}/evidence/links?${q}`,
  );
}
export async function listEvidenceItems(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "20", ...params });
  return api<{ total: number; page: number; per_page: number; items: EvidenceSnapshot[] }>(
    `/cases/${caseId}/evidence/items?${q}`,
  );
}
export async function getEvidenceItem(caseId: string, refId: string) {
  return api<{ evidence: EvidenceSnapshot; links: EvidenceLink[]; version: EvidenceVersion }>(
    `/cases/${caseId}/evidence/items/${refId}`,
  );
}
export async function getClaimEvidence(caseId: string, claimId: string) {
  return api<{ claim: ClaimSnapshot; coverage: string; links: Record<string, EvidenceLink[]>; contradictions: unknown[]; version: EvidenceVersion }>(
    `/cases/${caseId}/evidence/claims/${claimId}`,
  );
}
export async function regenerateEvidence(caseId: string, reason = "") {
  return api<{ version: EvidenceVersion | null; queued: boolean; reused?: boolean; hint?: string }>(
    `/cases/${caseId}/evidence/regenerate`, { method: "POST", body: JSON.stringify({ reason }) },
  );
}
export async function reviewLink(caseId: string, linkId: string, action: string, relationshipType = "", note = "") {
  return api<{ link: EvidenceLink }>(`/cases/${caseId}/evidence/links/${linkId}`, {
    method: "PATCH",
    body: JSON.stringify({ action, relationship_type: relationshipType, note }),
  });
}
export async function addManualLink(caseId: string, payload: Record<string, string>) {
  return api<{ manual_link: { id: string; status: string }; link?: EvidenceLink; hint?: string }>(
    `/cases/${caseId}/evidence/links`, { method: "POST", body: JSON.stringify(payload) },
  );
}
