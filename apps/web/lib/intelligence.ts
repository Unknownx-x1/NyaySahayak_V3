// Intelligence workspace metadata. Server data is source of truth; these map codes to UI.
export const INTEL_KINDS = [
  { slug: "entities", label: "Parties & Entities", columns: ["name_as_written", "category", "roles"] },
  { slug: "facts", label: "Facts", columns: ["statement_text", "epistemic", "fact_category"] },
  { slug: "claims", label: "Claims", columns: ["title", "claim_kind", "claimant"] },
  { slug: "events", label: "Timeline", columns: ["description", "date_as_written", "date_precision"] },
  { slug: "legal-references", label: "Legal References", columns: ["act_name", "provision", "citation_string"] },
  { slug: "evidence", label: "Evidence", columns: ["description", "evidence_type", "exhibit_ref"] },
  { slug: "financials", label: "Financials", columns: ["amount_text", "amount_value", "payment_status"] },
  { slug: "contradictions", label: "Potential Inconsistencies", columns: ["reason"] },
  { slug: "classifications", label: "Document Types", columns: ["predicted_type", "rationale"] },
] as const;
export type IntelKind = (typeof INTEL_KINDS)[number]["slug"];

export const EPISTEMIC_LABELS: Record<string, { label: string; tone: string }> = {
  ALLEGATION: { label: "Allegation", tone: "var(--status-disputed)" },
  ADMISSION: { label: "Admission", tone: "var(--accent-primary)" },
  DENIAL: { label: "Denial", tone: "var(--status-contradicted)" },
  DOCUMENTARY_STATEMENT: { label: "Documentary statement", tone: "var(--ink-secondary)" },
  DISPUTED: { label: "Disputed", tone: "var(--status-contradicted)" },
  AI_INFERENCE: { label: "AI inference", tone: "var(--accent-copper-ink)" },
  UNKNOWN: { label: "Unknown status", tone: "var(--ink-secondary)" },
};
export const REVIEW_LABELS: Record<string, { label: string; tone: string }> = {
  PENDING_REVIEW: { label: "Pending review", tone: "var(--status-disputed)" },
  ACCEPTED: { label: "Accepted", tone: "var(--status-verified)" },
  REJECTED: { label: "Rejected", tone: "var(--status-contradicted)" },
  CORRECTED: { label: "Corrected", tone: "var(--accent-primary)" },
  NEEDS_CLARIFICATION: { label: "Needs clarification", tone: "var(--status-contradicted)" },
};
// Fields a reviewer may correct per kind (mirrors backend REVIEWABLE_FIELDS).
export const CORRECTABLE_FIELDS: Record<string, string[]> = {
  entities: ["name_as_written", "category", "roles"],
  facts: ["statement_text", "fact_category", "epistemic", "attributed_to"],
  claims: ["title", "description", "claimant", "opposing_party", "claim_kind", "relief_requested"],
  events: ["description", "event_category", "date_as_written", "normalized_date", "date_precision"],
  "legal-references": ["act_name", "provision", "subsection", "article_rule", "case_name", "citation_string"],
  evidence: ["description", "evidence_type", "exhibit_ref", "related_party", "evidence_presence"],
  financials: ["amount_text", "amount_value", "fin_category", "payer", "payee", "payment_status"],
  contradictions: ["reason"],
  classifications: [],
};
export function epistemicMeta(code: string) { return EPISTEMIC_LABELS[code] ?? { label: code, tone: "var(--ink-secondary)" }; }
export function reviewMeta(status: string) { return REVIEW_LABELS[status] ?? { label: status, tone: "var(--ink-secondary)" }; }
export function kindLabel(slug: string) { return INTEL_KINDS.find((k) => k.slug === slug)?.label ?? slug; }
export function formatValue(v: unknown, max = 220): string {
  if (v == null || v === "") return "—";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "—";
  const s = String(v);
  return s.length > max ? `${s.slice(0, max)}…` : s;
}
