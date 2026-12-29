import { Button, FolioRef, StatusBadge } from "@nyaysahayak/ui";
export default function DesignSystemPage() {
  const statuses = ["allegation", "fact", "disputed", "inference", "missing", "verified"] as const;
  return <main className="mx-auto max-w-5xl px-6 py-12">
    <h1 className="font-serif text-4xl">Design system verification</h1>
    <p className="mt-2 text-sm text-[var(--ink-secondary)]">Tokens generated from packages/design-tokens/tokens.json. No token values are duplicated here.</p>
    <section className="mt-8"><h2 className="font-semibold">Buttons</h2><div className="mt-3 flex flex-wrap gap-3"><Button>Primary</Button><Button variant="secondary">Secondary</Button><Button variant="ghost">Ghost</Button><Button variant="danger">Danger</Button><Button disabled>Disabled</Button></div></section>
    <section className="mt-8"><h2 className="font-semibold">Provenance</h2><div className="mt-3 flex flex-wrap items-center gap-3"><FolioRef doc={12} page={34} />{statuses.map(s => <StatusBadge key={s} status={s} />)}</div></section>
    <section className="mt-8 grid gap-3 sm:grid-cols-4">{["var(--surface-sunken)", "var(--accent-primary)", "var(--accent-copper)", "var(--status-verified)"].map(v => <div key={v} className="h-16 rounded-[var(--radius-card)] border border-[var(--line-default)]" style={{ background: v }} />)}</section>
    <section className="mt-8"><h2 className="font-semibold">States</h2><div className="mt-3 grid gap-3 sm:grid-cols-3"><div className="rounded-[var(--radius-card)] border border-[var(--line-default)] p-4"><p className="font-medium">Empty</p><p className="text-sm text-[var(--ink-secondary)]">No documents yet. Upload the plaint to begin.</p></div><div className="rounded-[var(--radius-card)] border border-[var(--line-default)] p-4" role="alert"><p className="font-medium">Error</p><p className="text-sm">Processing failed. Retry available.</p></div><div className="rounded-[var(--radius-card)] border border-[var(--line-default)] p-4"><p className="font-medium">Loading</p><div className="mt-2 h-3 animate-pulse rounded bg-[var(--surface-sunken)]" /></div></div></section>
  </main>;
}
