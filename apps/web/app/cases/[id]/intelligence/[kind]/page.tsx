"use client";
import Link from "next/link"; import { useParams } from "next/navigation"; import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell, inputCls } from "@/components/shell";
import { api, type IntelItem } from "@/lib/api";
import { CORRECTABLE_FIELDS, epistemicMeta, formatValue, INTEL_KINDS, kindLabel, reviewMeta } from "@/lib/intelligence";

function Tone({ tone, label }: { tone: string; label: string }) {
  return <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium"><span aria-hidden="true" style={{ color: tone }}>●</span>{label}</span>;
}

export default function KindPage() {
  const { id, kind } = useParams<{ id: string; kind: string }>();
  const meta = INTEL_KINDS.find((k) => k.slug === kind);
  const [items, setItems] = useState<IntelItem[] | null>(null);
  const [total, setTotal] = useState(0); const [page, setPage] = useState(1);
  const [q, setQ] = useState(""); const [status, setStatus] = useState(""); const [epistemic, setEpistemic] = useState("");
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [cField, setCField] = useState(""); const [cText, setCText] = useState(""); const [cNote, setCNote] = useState("");

  const load = useCallback(() => {
    if (!meta) return;
    const p = new URLSearchParams({ q, review_status: status, epistemic, page: String(page), per_page: "20" });
    api<{ items: IntelItem[]; total: number }>(`/cases/${id}/intelligence/${kind}?${p}`)
      .then((r) => { setItems(r.items); setTotal(r.total); })
      .catch((x) => setErr(x.message));
  }, [id, kind, q, status, epistemic, page, meta]);
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);

  async function review(item: IntelItem, action: "accept" | "reject" | "correct") {
    setErr(""); setMsg("");
    try {
      const body: Record<string, string> = { action, note: action === "correct" ? cNote : "" };
      if (action === "correct") { body.corrected_field = cField; body.corrected_text = cText; }
      await api(`/cases/${id}/intelligence/${kind}/${item.id}`, { method: "PATCH", body: JSON.stringify(body) });
      setMsg(action === "accept" ? "Item accepted." : action === "reject" ? "Item rejected." : "Correction saved; the original is preserved.");
      setCorrecting(null); setCText(""); setCNote(""); load();
    } catch (x) { setErr(x instanceof Error ? x.message : "Review failed."); }
  }

  if (!meta) return <Shell><p role="alert" className="text-sm text-[var(--status-contradicted)]">Unknown intelligence section: {kind}.</p><Link className="underline" href={`/cases/${id}/intelligence`}>Back to intelligence</Link></Shell>;

  function cell(col: string, item: IntelItem) {
    const v = item[col];
    if (col === "epistemic") { const m = epistemicMeta(String(v)); return <Tone tone={m.tone} label={m.label} />; }
    if (col === "amount_value" && typeof v === "number") return <span className="font-mono text-xs">{v.toLocaleString("en-IN")}</span>;
    if (col === "predicted_type") return <span className="font-mono text-xs">{formatValue(v)}</span>;
    return <span className={col === "reason" || col === "description" || col === "statement_text" || col === "title" ? "" : "font-mono text-xs"}>{formatValue(v)}</span>;
  }

  return <Shell>
    <p className="text-xs"><Link className="underline" href={`/cases/${id}/intelligence`}>← Back to intelligence</Link></p>
    <h1 className="mt-1 font-serif text-4xl">{meta.label}</h1>
    {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
    <div className="mt-5 flex flex-wrap gap-3">
      <input aria-label={`Search ${meta.label}`} placeholder="Search…" className={`${inputCls} max-w-xs`} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      <select aria-label="Review status" className={inputCls.replace("w-full", "w-auto")} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
        <option value="">All statuses</option>{["PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION"].map((s) => <option key={s} value={s}>{reviewMeta(s).label}</option>)}
      </select>
      {kind === "facts" && <select aria-label="Epistemic status" className={inputCls.replace("w-full", "w-auto")} value={epistemic} onChange={(e) => { setEpistemic(e.target.value); setPage(1); }}>
        <option value="">All epistemics</option>{["ALLEGATION", "ADMISSION", "DENIAL", "DOCUMENTARY_STATEMENT", "DISPUTED", "AI_INFERENCE", "UNKNOWN"].map((s) => <option key={s} value={s}>{epistemicMeta(s).label}</option>)}
      </select>}
    </div>

    {items === null && !err && <p className="mt-6 text-sm" aria-busy="true">Loading {meta.label.toLowerCase()}…</p>}
    {items && items.length === 0 && <div className="mt-6 rounded-[var(--radius-card)] border border-[var(--line-default)] p-5"><p className="font-medium">Nothing here yet</p><p className="mt-1 text-sm text-[var(--ink-secondary)]">Run extraction on a document first, or clear the filters. New facts, entities and references appear after the worker processes a document.</p></div>}

    {kind === "contradictions" && items && items.length > 0 && <ul className="mt-4 grid gap-3">
      {items.map((c) => { const m = reviewMeta(c.review_status); return <li key={c.id} className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
        <p className="text-xs font-medium uppercase tracking-widest" style={{ color: m.tone }}>Potential inconsistency — review required</p>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          <blockquote className="rounded border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-3 text-sm">“{formatValue(c.statement_a, 400)}”<footer className="mt-2 font-mono text-xs"><Link className="underline" href={`/cases/${id}/documents/${c.document_a_id}${c.page_a ? `?page=${c.page_a}` : ""}`}>Source A</Link>{c.page_a ? ` · p.${c.page_a}` : ""}</footer></blockquote>
          <blockquote className="rounded border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-3 text-sm">“{formatValue(c.statement_b, 400)}”<footer className="mt-2 font-mono text-xs"><Link className="underline" href={`/cases/${id}/documents/${c.document_b_id}${c.page_b ? `?page=${c.page_b}` : ""}`}>Source B</Link>{c.page_b ? ` · p.${c.page_b}` : ""}</footer></blockquote>
        </div>
        <p className="mt-3 text-sm">{formatValue(c.reason, 500)}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2"><Tone tone={m.tone} label={m.label} />
          <Button variant="secondary" onClick={() => review(c, "accept")}>Confirm</Button>
          <Button variant="ghost" onClick={() => review(c, "reject")}>Dismiss</Button></div>
      </li>; })}
    </ul>}

    {kind !== "contradictions" && items && items.length > 0 && <div className="mt-4 overflow-x-auto rounded-[var(--radius-card)] border border-[var(--line-default)]"><table className="w-full min-w-[760px] text-left text-sm">
      <thead className="bg-[var(--surface-sunken)]"><tr>{meta.columns.map((col) => <th key={col} className="p-3 font-medium">{col.replaceAll("_", " ")}</th>)}<th className="p-3 font-medium">Status</th><th className="p-3 font-medium">Review</th></tr></thead>
      <tbody>{items.map((item) => { const m = reviewMeta(item.review_status); return <tr key={item.id} className="border-t border-[var(--line-default)] align-top">
        {meta.columns.map((col) => <td key={col} className="max-w-[320px] p-3">{cell(col, item)}</td>)}
        <td className="p-3"><Tone tone={m.tone} label={m.label} /></td>
        <td className="p-3"><div className="flex flex-wrap gap-1">
          <Button variant="ghost" onClick={() => review(item, "accept")}>Accept</Button>
          <Button variant="ghost" onClick={() => review(item, "reject")}>Reject</Button>
          {(CORRECTABLE_FIELDS[kind] ?? []).length > 0 && <Button variant="ghost" onClick={() => { setCorrecting(correcting === item.id ? null : item.id); setCField(CORRECTABLE_FIELDS[kind]?.[0] ?? ""); setCText(""); setCNote(""); }}>Correct</Button>}
        </div></td>
      </tr>; })}</tbody></table></div>}

    {kind !== "contradictions" && items && items.length > 0 && <ul className="mt-4 grid gap-2">
      {items.map((item) => <li key={item.id}>
        <details className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] px-3 py-2 text-sm">
          <summary className="cursor-pointer text-[var(--ink-secondary)]">Source & provenance for “{formatValue(item[meta.columns[0]], 80)}”</summary>
          <div className="mt-2 grid gap-1">
            <p><span className="font-mono text-xs text-[var(--accent-copper-ink)]">p.{item.page_number ?? "—"} · {formatValue(item.extraction_method)} · confidence {Math.round(Number(item.confidence) * 100)}%</span> <Link className="underline" href={`/cases/${id}/documents/${item.document_id}${item.page_number ? `?page=${item.page_number}` : ""}`}>Open source document</Link></p>
            {item.quote_text ? <blockquote className="border-l-2 border-[var(--accent-copper)] bg-[var(--surface-base)] p-2 text-sm">“{item.quote_text}”</blockquote> : null}
            {item.corrected_text ? <p className="text-sm"><span className="font-medium">Correction ({item.corrected_field}):</span> {item.corrected_text}{item.reviewer_note ? ` — note: ${item.reviewer_note}` : ""}</p> : item.reviewer_note ? <p className="text-sm text-[var(--ink-secondary)]">Note: {item.reviewer_note}</p> : null}
            {Array.isArray(item.mentions) && item.mentions.length > 0 ? <p className="text-xs text-[var(--ink-secondary)]">Mentioned on pages: {(item.mentions as { page_number: number }[]).map((x) => x.page_number).join(", ")}</p> : null}
            {kind === "entities" && Array.isArray((item as Record<string, unknown>).aliases) && ((item as Record<string, unknown>).aliases as unknown[]).length > 0 ? <p className="text-xs text-[var(--ink-secondary)]">Aliases: {formatValue((item as Record<string, unknown>).aliases)}</p> : null}
          </div>
        </details>
        {correcting === item.id && <form className="mt-2 grid max-w-xl gap-2 rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-3" onSubmit={(e) => { e.preventDefault(); review(item, "correct"); }}>
          <label className="grid gap-1 text-sm font-medium">Field to correct<select className={inputCls} value={cField} onChange={(e) => setCField(e.target.value)}>{(CORRECTABLE_FIELDS[kind] ?? []).map((f) => <option key={f} value={f}>{f}</option>)}</select></label>
          <label className="grid gap-1 text-sm font-medium">Corrected value<textarea className={inputCls} rows={3} required value={cText} onChange={(e) => setCText(e.target.value)} /></label>
          <label className="grid gap-1 text-sm font-medium">Reviewer note (optional)<input className={inputCls} value={cNote} onChange={(e) => setCNote(e.target.value)} /></label>
          <div className="flex gap-2"><Button type="submit">Save correction</Button><Button type="button" variant="ghost" onClick={() => setCorrecting(null)}>Cancel</Button></div>
        </form>}
      </li>)}
    </ul>}

    {total > 20 && <div className="mt-4 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button><span>Page {page} of {Math.ceil(total / 20)}</span><Button variant="secondary" disabled={page * 20 >= total} onClick={() => setPage(page + 1)}>Next</Button></div>}
    <p className="mt-8 text-xs text-[var(--ink-secondary)]">Epistemic labels describe what the document does — alleges, admits, denies, or merely records — never whether it is true. {kindLabel(kind)} listings are text tables by design so no information lives only in a visualisation.</p>
  </Shell>;
}
