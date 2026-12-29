// Case timeline client helpers. Occurrence dates are display-only copies of
// extracted (or human-corrected) values; document dates stay separate.
import { api } from "./api";

export const DATE_STATUSES = ["EXACT", "APPROXIMATE", "UNCERTAIN", "UNDATED"] as const;

export type TimelineVersion = {
  id: string; case_id: string; version_number: number; status: string; stale: boolean;
  run_ids: string[]; document_ids: string[]; event_count: number; conflict_count: number;
  undated_count: number; stats: Record<string, unknown>; error_message: string;
  created_at: string | null; updated_at: string | null;
};

export type TimelineEntry = {
  id: string; version_id: string; entry_key: string; event_id: string;
  description: string; event_category: string;
  date_as_written: string; normalized_date: string | null;
  date_precision: string; date_status: string; sort_key: string;
  document_date: string | null; document_id: string | null; document_name: string;
  page_number: number | null; quote_text: string; extraction_run_id: string;
  entities: string[]; related_claim_ids: string[]; related_evidence_ids: string[];
  origin: string; confidence: number; review_status: string;
  reviewed_by: string | null; reviewed_at: string | null; reviewer_note: string;
  conflict_group_id: string | null; graph_node_key: string;
  provenance: Record<string, unknown>; created_at: string | null;
};

export type TimelineConflict = {
  id: string; version_id: string; conflict_group_id: string;
  entry_ids: string[]; reason: string;
  statements: { entry_key: string; document_id: string; document_name?: string; page_number: number | null; date_as_written: string; normalized_date: string | null; quote: string }[];
  review_status: string; reviewed_by: string | null;
  reviewed_at: string | null; reviewer_note: string;
};

export type TimelineOverview = {
  version: TimelineVersion | null; stale: boolean; versions_total: number;
  date_status_counts: Record<string, number>; category_counts: Record<string, number>;
  documents: { id: string; name: string }[];
  hint: string;
};

export const DATE_STATUS_META: Record<string, { label: string; tone: string }> = {
  EXACT: { label: "Exact date", tone: "var(--accent-primary)" },
  APPROXIMATE: { label: "Approximate", tone: "var(--accent-copper-ink)" },
  UNCERTAIN: { label: "Uncertain", tone: "var(--status-disputed)" },
  UNDATED: { label: "Undated", tone: "var(--status-missing)" },
};

export const PRECISION_META: Record<string, string> = {
  exact: "Exact date",
  month: "Month and year",
  year: "Year only",
  range: "Date range",
  relative: "Relative date",
  unknown: "Unknown",
};

export function dateStatusMeta(s: string) {
  return DATE_STATUS_META[s] ?? { label: s, tone: "var(--ink-secondary)" };
}
export function precisionLabel(p: string) {
  return PRECISION_META[p] ?? p;
}

/** Group consecutive same-bucket entries for the vertical timeline. Pure. */
export function bucketLabel(e: TimelineEntry): string {
  if (!e.normalized_date) {
    return e.date_precision === "relative" && e.date_as_written
      ? `Relative date — ${e.date_as_written}`
      : "Undated";
  }
  if (e.date_precision === "year" || e.normalized_date.length === 4) return e.normalized_date;
  if (e.date_precision === "month" || e.normalized_date.length === 7) return e.normalized_date;
  return e.normalized_date;
}

/** Chronological sort by the server-provided sort key. Undated ("~~~~") last.
 * Uses code-unit order to match the server (Python string ordering). Pure. */
export function sortEntries(entries: TimelineEntry[], dir: "asc" | "desc" = "asc"): TimelineEntry[] {
  const key = (e: TimelineEntry) => e.sort_key || "~~~~";
  const sorted = [...entries].sort((a, b) =>
    key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : (a.entry_key < b.entry_key ? -1 : 1),
  );
  return dir === "asc" ? sorted : sorted.reverse();
}

export async function getTimelineOverview(caseId: string) {
  return api<TimelineOverview>(`/cases/${caseId}/timeline/overview`);
}
export async function listTimelineVersions(caseId: string) {
  return api<{ versions: TimelineVersion[]; total: number }>(`/cases/${caseId}/timeline/versions`);
}
export async function listTimelineEvents(caseId: string, params: Record<string, string>) {
  const q = new URLSearchParams({ per_page: "50", ...params });
  return api<{ version: TimelineVersion; total: number; page: number; per_page: number; events: TimelineEntry[] }>(
    `/cases/${caseId}/timeline/events?${q}`,
  );
}
export async function getTimelineEntry(caseId: string, entryId: string) {
  return api<{ entry: TimelineEntry; related_claims: { id: string; title: string }[]; related_evidence: { id: string; label: string }[]; conflicts: TimelineConflict[]; version: TimelineVersion }>(
    `/cases/${caseId}/timeline/events/${entryId}`,
  );
}
export async function listTimelineConflicts(caseId: string, params: Record<string, string> = {}) {
  const q = new URLSearchParams({ per_page: "20", ...params });
  return api<{ version: TimelineVersion; total: number; conflicts: TimelineConflict[] }>(
    `/cases/${caseId}/timeline/conflicts?${q}`,
  );
}
export async function regenerateTimeline(caseId: string, reason = "") {
  return api<{ version: TimelineVersion | null; queued: boolean; reused?: boolean; hint?: string }>(
    `/cases/${caseId}/timeline/regenerate`, { method: "POST", body: JSON.stringify({ reason }) },
  );
}
export async function reviewTimelineEntry(caseId: string, entryId: string, action: string, note = "") {
  return api<{ entry: TimelineEntry }>(`/cases/${caseId}/timeline/events/${entryId}`, {
    method: "PATCH",
    body: JSON.stringify({ action, note }),
  });
}
export async function correctTimelineDate(caseId: string, entryId: string, payload: Record<string, string>) {
  return api<{ entry: TimelineEntry }>(`/cases/${caseId}/timeline/events/${entryId}/date`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}
export async function reviewTimelineConflict(caseId: string, conflictId: string, action: string, note = "") {
  return api<{ conflict: TimelineConflict }>(`/cases/${caseId}/timeline/conflicts/${conflictId}`, {
    method: "PATCH",
    body: JSON.stringify({ action, note }),
  });
}
