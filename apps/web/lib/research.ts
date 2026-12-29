// Legal research client. Server data is the source of truth; no fabricated
// authorities, ratings, or relevance percentages are ever synthesized here.
import { api } from "./api";

export type LegalSource = {
  id: string; source_key: string; name: string; category: string;
  jurisdiction: string; court: string; official: boolean;
  access_method: string; base_url: string; licensing: Record<string, unknown>;
  attribution: string; enabled: boolean; health: string;
  last_sync_at: string | null; sync_error: string;
};

export type Statute = {
  id: string; title: string; short_title: string; act_number: string;
  year: number | null; enactment_date: string | null;
  commencement_date: string | null; issuing_authority: string;
  jurisdiction: string; official_source_url: string; source_doc_ref: string;
  status: string; is_fixture: boolean; fixture_warning: string;
};

export type Provision = {
  id: string; statute_id: string; statute_title: string; statute_short: string;
  section_number: string; heading: string; provision_text: string;
  subsections: unknown[]; commencement_date: string | null;
  enactment_date: string | null; effective_from: string | null;
  effective_to: string | null; amendment_history: unknown[];
  repeal_info: string; official_source_ref: string;
  verification_status: string; is_fixture: boolean; fixture_warning: string;
  matched_on?: string[];
};

export type JudgmentCard = {
  id: string; case_title: string; court: string; court_level: string;
  bench: string; case_number: string; judgment_date: string | null;
  neutral_citation: string; reported_citation: string;
  statutes_cited: string[]; source_url: string; source_type: string;
  verification_status: string; verification_note: string;
  is_fixture: boolean; fixture_warning: string; excerpt: string;
  matched_on?: string[]; methods?: string[];
};

export type Citation = {
  source_ref: string; key: string; kind: string; title: string;
  quote: string; supports_points: number[];
  meta: Record<string, string | boolean | null>;
};

export type ResearchReport = {
  id: string; query_id: string; organization_id: string;
  case_id: string | null; question: string; synthesis: string;
  sources: { key: string; kind: string; title: string; meta: Record<string, unknown>; matched_on: string[] }[];
  passages: { key: string; kind: string; title: string; text: string; meta: Record<string, unknown>; matched_on: string[]; methods: string[]; score: number }[];
  citations: Citation[]; statutes_used: { key: string; title: string; meta: Record<string, unknown> }[];
  verification: Record<string, unknown>;
  limitations: string[]; gaps: string[]; engine: string;
  research_timestamp: string | null;
};

export const DISCLAIMER =
  "AI-assisted legal research. Verify authorities and applicability before relying on them in legal proceedings.";

export function hasFixtureWarning(item: { is_fixture?: boolean }): boolean {
  return item.is_fixture === true;
}

export function authorityLabel(kind: string, title: string): string {
  const k = (kind || "").toLowerCase();
  if (k === "judgment") return `Judgment — ${title}`;
  if (k === "statute") return `Statute — ${title}`;
  if (k === "provision") return `Provision — ${title}`;
  if (k === "paragraph") return `Paragraph — ${title}`;
  if (k === "proposition") return `Legal proposition — ${title}`;
  return title;
}

export function matchSummary(matched_on: string[] | undefined): string {
  if (!matched_on || matched_on.length === 0) return "No match explanation.";
  return `Why matched: ${matched_on.join("; ")}`;
}

export async function listSources() {
  return api<{ sources: LegalSource[]; disclaimer: string }>("/research/sources");
}
export async function syncSource(source_key: string, organization_id?: string) {
  return api<{ queued?: boolean; status?: string; reason?: string; source_key: string }>(
    "/research/sync", { method: "POST", body: JSON.stringify({ source_key, organization_id }) });
}
export async function ingestFixtures(organization_id: string) {
  return api<Record<string, unknown>>("/research/ingest-fixtures",
    { method: "POST", body: JSON.stringify({ organization_id }) });
}
export async function listStatutes(params: Record<string, string | number> = {}) {
  const q = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();
  return api<{ total: number; page: number; per_page: number; statutes: Statute[] }>(
    `/research/statutes?${q}`);
}
export async function statuteDetail(id: string) {
  return api<{ statute: Statute; versions: Record<string, unknown>[]; provisions: Record<string, unknown>[]; relationships: Record<string, unknown>[] }>(
    `/research/statutes/${id}`);
}
export async function listProvisions(params: Record<string, string> = {}) {
  const q = new URLSearchParams(params).toString();
  return api<{ total: number; page: number; per_page: number; provisions: Provision[] }>(
    `/research/provisions?${q}`);
}
export async function provisionAsOf(statute_ref: string, section: string, as_of: string) {
  const q = new URLSearchParams({ statute_ref, section, as_of }).toString();
  return api<{ provision: Provision | null; resolution: Record<string, unknown>; disclaimer: string }>(
    `/research/provisions/as-of?${q}`);
}
export async function listJudgments(params: Record<string, string> = {}) {
  const q = new URLSearchParams(params).toString();
  return api<{ total: number; page: number; per_page: number; judgments: JudgmentCard[]; disclaimer: string }>(
    `/research/judgments?${q}`);
}
export async function judgmentDetail(id: string) {
  return api<{ judgment: JudgmentCard; full_text_available: boolean; paragraphs: Record<string, unknown>[]; analysis: Record<string, unknown>; citations_out: Record<string, unknown>[]; cited_by: Record<string, unknown>[]; propositions: Record<string, unknown>[]; disclaimer: string }>(
    `/research/judgments/${id}`);
}
export async function runQuery(body: { question: string; case_id?: string; organization_id?: string; filters?: Record<string, string>; as_of?: string }) {
  return api<{ report: ResearchReport; disclaimer: string }>("/research/query",
    { method: "POST", body: JSON.stringify(body) });
}
export async function getReport(id: string) {
  return api<{ report: ResearchReport; disclaimer: string }>(`/research/reports/${id}`);
}
export async function listReports(params: Record<string, string> = {}) {
  const q = new URLSearchParams(params).toString();
  return api<{ total: number; reports: { id: string; question: string; case_id: string | null; engine: string; citations: number; research_timestamp: string | null }[] }>(
    `/research/reports?${q}`);
}
export async function savedForCase(caseId: string) {
  return api<{ saved: { id: string; authority_kind: string; authority_id: string; title: string; note: string }[]; total: number }>(
    `/cases/${caseId}/research/saved`);
}
export async function saveAuthority(caseId: string, authority_kind: string, authority_id: string, note = "") {
  return api<{ saved: unknown }>("/cases/" + caseId + "/research/saved",
    { method: "POST", body: JSON.stringify({ authority_kind, authority_id, note }) });
}
export async function transitions(as_of = "") {
  const q = as_of ? `?as_of=${encodeURIComponent(as_of)}` : "";
  return api<{ pairs: { from: string; to: string; commencement: string; relationships: unknown[]; applicability_note: string }[]; warning: string }>(
    `/research/transitions${q}`);
}
