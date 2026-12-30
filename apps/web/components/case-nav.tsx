"use client";
/* Single source of truth for case-level navigation (Phase 10 §3.1).
 * Every case page renders the same twelve sections in the same order;
 * the current section is a labelled span, everything else a link. */
import Link from "next/link";

export const CASE_SECTIONS = [
  ["overview", "Overview", ""],
  ["documents", "Documents", "/documents"],
  ["intelligence", "Intelligence", "/intelligence"],
  ["chat", "Ask Case", "/chat"],
  ["graph", "Master Graph", "/graph"],
  ["evidence", "Evidence", "/evidence"],
  ["timeline", "Timeline", "/timeline"],
  ["research", "Legal Research", "/research"],
  ["citations", "Citation Lab", "/citations"],
  ["arena", "Courtroom Arena", "/arena"],
  ["reports", "Reports", "/reports"],
  ["activity", "Activity", "#activity"],
] as const;

export type CaseSectionKey = (typeof CASE_SECTIONS)[number][0];

export function CaseNav({ id, current }: { id: string; current: CaseSectionKey | string }) {
  const itemClass = "inline-flex min-h-[var(--control-min-size)] items-center whitespace-nowrap rounded-[var(--radius-control)] px-3 text-sm font-medium";
  return (
    <nav aria-label="Case sections" className="mb-5 flex flex-wrap gap-1 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-1.5">
      {CASE_SECTIONS.map(([key, label, href]) =>
        key === current ? (
          <span key={key} aria-current="page" className={`${itemClass} bg-[var(--accent-primary)] text-white`}>{label}</span>
        ) : (
          <Link key={key} className={`${itemClass} text-[var(--ink-secondary)] hover:bg-[var(--surface-sunken)] hover:text-[var(--ink-primary)]`} href={`/cases/${id}${href}`}>{label}</Link>
        ),
      )}
    </nav>
  );
}
