import Link from "next/link";
import { buttonClassName } from "@nyaysahayak/ui";

const WORKFLOW = [
  ["Upload the case file", "Ingest pleadings, orders, and evidence. Every page is preserved with its source."],
  ["Extract intelligence", "Facts, claims, parties, events, and evidence references — each quoted from its page."],
  ["Connect the record", "The Master Case Graph links facts, claims, evidence, and contradictions in one view."],
  ["Research the law", "Find Indian statutes, provisions, and judgments with source provenance."],
  ["Verify citations", "Six independent checks: existence, identity, source, quotation, proposition, traceability."],
  ["Stress-test arguments", "Courtroom Arena challenges the case from opposing counsel, bench, and critic roles."],
  ["Prepare the report", "Generate a grounded PDF/DOCX preparation report with full source references."],
] as const;

const MODULES = [
  ["Case management", "Matters, parties, roles, and per-case access control."],
  ["Documents & OCR", "Ingestion with page-level text, processing states, and originals preserved."],
  ["Document intelligence", "Human-reviewable extraction with verbatim quotes and page numbers."],
  ["Ask Case", "Grounded answers that cite their pages — or say the record lacks evidence."],
  ["Master Case Graph", "Versioned graph of the whole case; contradictions flagged, never decided."],
  ["Evidence mapping", "Claim-to-evidence links marked explicit, suggested, or human-created."],
  ["Timeline", "Chronology with date precision and conflicting-date warnings."],
  ["Legal research", "Statutes with version history, judgments with paragraph provenance."],
  ["Citation Lab", "Every legal proposition checked against its actual source passage."],
  ["Courtroom Arena", "Adversarial preparation. A simulation — not a judicial outcome."],
  ["Reports", "Professional preparation reports with provenance and disclaimers intact."],
  ["Multi-tenancy", "Organization isolation, case permissions, and audit logging throughout."],
] as const;

const PRINCIPLES = [
  ["Allegations stay allegations", "The platform never silently converts a party's claim into an established fact."],
  ["Citations are never invented", "Every authority traces to a retrieved source; fixtures are labelled as fixtures."],
  ["Uncertainty is shown", "Missing evidence, stale snapshots, and unverified points stay visible."],
] as const;

export default function Home() {
  return <main>
    <section className="mx-auto max-w-5xl px-6 pb-14 pt-16">
      <p className="text-xs font-medium uppercase tracking-widest text-[var(--accent-copper-ink)]">NyaySahayak 2.0 · Legal intelligence workspace</p>
      <h1 className="mt-4 max-w-3xl font-serif text-5xl leading-tight sm:text-6xl">From case files to courtroom preparation.</h1>
      <p className="mt-6 max-w-2xl text-base leading-relaxed text-[var(--ink-secondary)]">NyaySahayak turns unstructured Indian litigation files into structured, connected, and traceable case intelligence — so a lawyer can understand the record, research the law, verify every citation, stress-test arguments, and walk in prepared.</p>
      <div className="mt-8 flex flex-wrap gap-3"><Link href="/register" className={buttonClassName()}>Create account</Link><Link href="/login" className={buttonClassName("secondary")}>Sign in</Link></div>
    </section>

    <section className="border-t border-[var(--line-default)] bg-[var(--surface-raised)]">
      <div className="mx-auto max-w-5xl px-6 py-14">
        <h2 className="font-serif text-3xl">How a case moves through the workspace</h2>
        <ol className="mt-8 grid gap-px overflow-hidden rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--line-default)] sm:grid-cols-2 lg:grid-cols-3">
          {WORKFLOW.map(([title, body], i) => <li key={title} className="bg-[var(--surface-raised)] p-5"><p className="font-mono text-xs text-[var(--accent-copper-ink)]">{String(i + 1).padStart(2, "0")}</p><p className="mt-2 font-medium">{title}</p><p className="mt-1 text-sm leading-relaxed text-[var(--ink-secondary)]">{body}</p></li>)}
        </ol>
      </div>
    </section>

    <section className="mx-auto max-w-5xl px-6 py-14">
      <h2 className="font-serif text-3xl">One workspace, twelve capabilities</h2>
      <ul className="mt-8 grid gap-4 sm:grid-cols-2">
        {MODULES.map(([title, body]) => <li key={title} className="rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">{title}</p><p className="mt-1 text-sm leading-relaxed text-[var(--ink-secondary)]">{body}</p></li>)}
      </ul>
    </section>

    <section className="border-t border-[var(--line-default)] bg-[var(--surface-raised)]">
      <div className="mx-auto max-w-5xl px-6 py-14">
        <h2 className="font-serif text-3xl">Trust is a feature</h2>
        <ul className="mt-8 grid gap-4 sm:grid-cols-3">
          {PRINCIPLES.map(([title, body]) => <li key={title}><p className="font-serif text-xl">{title}</p><p className="mt-1 text-sm leading-relaxed text-[var(--ink-secondary)]">{body}</p></li>)}
        </ul>
        <p className="mt-8 max-w-3xl text-sm leading-relaxed text-[var(--ink-secondary)]">NyaySahayak provides AI-assisted legal research, document intelligence, and case preparation tools. It does not replace professional legal judgment. AI-generated findings must be independently reviewed. Courtroom simulations are hypothetical and do not predict judicial outcomes.</p>
        <div className="mt-6 flex flex-wrap gap-3"><Link href="/register" className={buttonClassName()}>Start preparing</Link><Link href="/design-system" className={buttonClassName("ghost")}>Design system</Link></div>
      </div>
    </section>

    <footer className="border-t border-[var(--line-default)]">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-xs text-[var(--ink-secondary)]">
        <p className="font-serif text-base text-[var(--ink-primary)]">NyaySahayak</p>
        <p>AI-assisted legal intelligence. Verify authorities before relying on them.</p>
      </div>
    </footer>
  </main>;
}
