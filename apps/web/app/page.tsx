import Link from "next/link";
import { Button } from "@nyaysahayak/ui";
export default function Home() {
  return <main className="mx-auto max-w-5xl px-6 py-16">
    <p className="text-xs font-medium uppercase tracking-widest text-[var(--accent-copper-ink)]">NyaySahayak 2.0 · Phase 0 shell</p>
    <h1 className="mt-4 font-serif text-6xl leading-none">The case file, made intelligent.</h1>
    <p className="mt-6 max-w-2xl text-base text-[var(--ink-secondary)]">Turn unstructured legal case files into structured, connected and traceable case intelligence. This is the Phase 0 application shell — product modules arrive in Phases 1–10.</p>
    <div className="mt-8 flex gap-3"><Link href="/register"><Button>Create account</Button></Link><Link href="/login"><Button variant="secondary">Sign in</Button></Link><Link href="/design-system"><Button variant="ghost">Design system</Button></Link></div>
    <p className="mt-10 text-xs text-[var(--ink-secondary)]">AI assistance — not a substitute for professional legal judgment.</p>
  </main>;
}
