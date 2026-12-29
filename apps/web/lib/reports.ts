// Case preparation reports client. Server data is the source of truth;
// this module never invents sections, versions, or readiness scores.
import { api, fileUrl } from "./api";

export const REPORT_TYPES = [
  "full_preparation",
  "evidence_only",
  "research_only",
  "citation_only",
  "arena_only",
] as const;

export const REPORT_TYPE_LABELS: Record<string, string> = {
  full_preparation: "Full case preparation",
  evidence_only: "Evidence report",
  research_only: "Legal research report",
  citation_only: "Citation verification report",
  arena_only: "Courtroom preparation report",
};

export type ReportThread = {
  id: string; organization_id: string; case_id: string;
  report_type: string; title: string; status: string;
  latest_version_number: number; stale: boolean; error_message: string;
  created_at: string | null; updated_at: string | null;
};

export type ReportVersion = {
  id: string; report_id: string; version_number: number; status: string;
  config: Record<string, unknown>; config_hash: string;
  source_fingerprint: string; section_order: string[];
  pdf_sha256: string; docx_sha256: string; pdf_pages: number;
  has_pdf: boolean; has_docx: boolean; error_message: string;
  created_at: string | null;
};

export type ReportConfig = {
  sections: string[];
  document_ids: string[]; claim_ids: string[];
  research_report_ids: string[]; citation_check_ids: string[];
  simulation_ids: string[];
  timeline_from: string; timeline_to: string;
  include_unreviewed: boolean; source_detail: string;
};

export const REPORT_DISCLAIMER =
  "AI-assisted case preparation report. Verify facts, citations and authorities against the sources listed in the Source index before reliance.";

export function reportTypeLabel(t: string): string {
  return REPORT_TYPE_LABELS[t] ?? t;
}

export function versionStatusTone(status: string): string {
  switch (status) {
    case "COMPLETED":
      return "verified";
    case "FAILED":
      return "contradicted";
    case "QUEUED":
    case "GENERATING":
      return "pending";
    case "CANCELLED":
      return "unclear";
    default:
      return "pending";
  }
}

/** Workflow states only — never a readiness percentage. */
export function isTerminal(status: string): boolean {
  return status === "COMPLETED" || status === "FAILED" || status === "CANCELLED";
}

export function defaultConfig(reportType: string, sections: string[]): ReportConfig {
  return {
    sections, document_ids: [], claim_ids: [],
    research_report_ids: [], citation_check_ids: [], simulation_ids: [],
    timeline_from: "", timeline_to: "",
    include_unreviewed: false, source_detail: "standard",
  };
}

export async function workspaceOverview(caseId: string) {
  return api<{
    case: Record<string, unknown>; counts: Record<string, number | string>;
    preparation: { key: string; label: string; done: boolean; href: string }[];
    activity: { id: string; action: string; created_at: string | null }[];
    disclaimer: string;
  }>(`/cases/${caseId}/workspace/overview`);
}

export async function listReports(caseId: string) {
  return api<{ total: number; reports: ReportThread[] }>(`/cases/${caseId}/reports`);
}

export async function createReport(caseId: string, report_type: string, title: string) {
  return api<{ report: ReportThread; sections: Record<string, string>; disclaimer: string }>(
    `/cases/${caseId}/reports`, { method: "POST", body: JSON.stringify({ report_type, title }) });
}

export async function getReportThread(caseId: string, reportId: string) {
  return api<{ report: ReportThread; versions: ReportVersion[]; disclaimer: string }>(
    `/cases/${caseId}/reports/${reportId}`);
}

export async function previewReport(caseId: string, reportId: string, config?: ReportConfig) {
  return api<{
    outline: { sections: { key: string; label: string; items: number }[]; warnings: string[]; excluded_unreviewed: boolean; include_unreviewed: boolean; fingerprint: string };
    snapshot_warnings: string[]; disclaimer: string;
  }>(`/cases/${caseId}/reports/${reportId}/preview`,
    { method: "POST", body: JSON.stringify(config ? { config } : {}) });
}

export async function generateReport(caseId: string, reportId: string, config?: ReportConfig) {
  return api<{ report: ReportThread; state: string; version_number: number; disclaimer: string }>(
    `/cases/${caseId}/reports/${reportId}/generate`,
    { method: "POST", body: JSON.stringify(config ? { config } : {}) });
}

export async function getVersion(caseId: string, reportId: string, version: number) {
  return api<{ report: ReportThread; version: ReportVersion & { warnings: string[]; excluded_unreviewed: boolean }; disclaimer: string }>(
    `/cases/${caseId}/reports/${reportId}/versions/${version}`);
}

export async function cancelReport(caseId: string, reportId: string) {
  return api<{ report: ReportThread }>(
    `/cases/${caseId}/reports/${reportId}/cancel`,
    { method: "POST", body: JSON.stringify({}) });
}

export function downloadHref(caseId: string, reportId: string, format: string, version = 0) {
  return fileUrl(`/cases/${caseId}/reports/${reportId}/download?format=${format}${version ? `&version=${version}` : ""}`);
}
