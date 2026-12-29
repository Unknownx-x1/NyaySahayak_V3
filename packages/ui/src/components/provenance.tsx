export type FactStatus = "allegation" | "fact" | "disputed" | "inference" | "missing" | "verified";
const labels: Record<FactStatus, string> = { allegation: "Allegation", fact: "Documentary fact", disputed: "Disputed", inference: "AI inference", missing: "Missing", verified: "Verified" };
export function FolioRef({ doc, page }: { doc: number; page: number }) {
  return <span className="font-mono text-xs text-[var(--accent-copper-ink)]">Doc {doc} · p.{page}</span>;
}
export function StatusBadge({ status }: { status: FactStatus }) {
  return <span className="inline-flex items-center gap-1 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium text-[var(--ink-primary)]"><span aria-hidden="true">●</span>{labels[status]}</span>;
}
