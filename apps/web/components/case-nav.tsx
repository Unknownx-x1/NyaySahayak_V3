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
  return (
    <nav aria-label="Case sections" className="flex flex-wrap gap-x-3 gap-y-2 border-b border-[var(--line-default)] pb-2 text-sm">
      {CASE_SECTIONS.map(([key, label, href]) =>
        key === current ? (
          <span key={key} aria-current="page" className="font-medium text-[var(--accent-primary)]">{label}</span>
        ) : (
          <Link key={key} className="underline" href={`/cases/${id}${href}`}>{label}</Link>
        ),
      )}
    </nav>
  );
}
