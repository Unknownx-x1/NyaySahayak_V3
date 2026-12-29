"use client";
/* Citation check detail: six independent dimension sections, quotation and
 * proposition comparison, human review, version history. Automated results
 * are never overwritten by review; failures stay visible. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@nyaysahayak/ui";
import { Shell, inputCls } from "@/components/shell";
import {
  CITATION_DISCLAIMER, DIMENSIONS, dimensionTone, getCandidates, getCheck,
  linkCheck, overallTone, rerunCheck, reviewCheck, reviewHistory,
  saveCheckAuthority, versionHistory,
  type CheckItem, type DimensionResult,
} from "@/lib/citations";

function Tone({ tone, label }: { tone: string; label: string }) {
  const color = tone === "verified" ? "var(--status-verified)" : tone === "contradicted" ? "var(--status-contradicted)" : tone === "disputed" ? "var(--status-disputed)" : "var(--ink-secondary)";
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line-default)] px-2 py-0.5 text-xs font-medium">
      <span aria-hidden="true" style={{ color }}>●</span>{label}
    </span>
  );
}

function DiffList({ diffs }: { diffs: { op: string; supplied: string; retrieved: string }[] }) {
  if (!diffs || diffs.length === 0) return null;
  return (
    <ul className="mt-2 grid gap-1 text-xs">
      {diffs.slice(0, 12).map((d, i) => (
        <li key={i} className="rounded border border-[var(--line-default)] p-2">
          <span className="font-mono font-medium">{d.op}</span>
          {d.supplied && <span className="block">supplied: “{d.supplied}”</span>}
          {d.retrieved && <span className="block">original: “{d.retrieved}”</span>}
        </li>
      ))}
    </ul>
  );
}

function DimensionSection({ dim, item }: { dim: DimensionResult; item: CheckItem | null }) {
  const ev = (dim.evidence ?? {}) as Record<string, unknown>;
  return (
    <section aria-label={`${dim.dimension} result`} className="rounded-[var(--radius-card)] border border-[var(--line-default)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-serif text-lg">{dim.dimension}</h3>
        <Tone tone={dimensionTone(dim.outcome)} label={dim.outcome} />
      </div>
      <p className="mt-2 text-sm">{dim.explanation}</p>
      <p className="mt-1 text-xs text-[var(--ink-secondary)]">
        Method: {dim.method || "—"}{dim.provider ? ` · ${dim.provider}` : ""}
        {typeof dim.confidence === "number" ? ` · confidence ${dim.confidence}` : ""} ·{" "}
        {dim.verified_at ? new Date(dim.verified_at).toLocaleString() : "unverified"} · review: {dim.review_status}
      </p>
      {dim.dimension === "IDENTITY" && item && item.mismatches.length > 0 && (
        <table className="mt-3 w-full text-xs">
          <caption className="text-left font-medium">Supplied vs retrieved</caption>
          <thead><tr><th className="text-left">Field</th><th className="text-left">Supplied</th><th className="text-left">Retrieved</th></tr></thead>
          <tbody>
            {item.mismatches.map((m, i) => (
              <tr key={i} className="border-t border-[var(--line-default)]">
                <td className="py-1 pr-2 font-mono">{m.field}</td><td className="py-1 pr-2">{m.supplied || "—"}</td><td className="py-1">{m.retrieved || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {dim.dimension === "QUOTATION" && (
        <div className="mt-2 text-sm">
          {typeof ev["retrieved_passage"] === "string" && ev["retrieved_passage"] && (
            <blockquote className="border-l-2 pl-3">Original: “{(ev["retrieved_passage"] as string).slice(0, 600)}”</blockquote>
          )}
          <DiffList diffs={(ev["diffs"] as { op: string; supplied: string; retrieved: string }[]) ?? []} />
          {Array.isArray(ev["material_changes"]) && ev["material_changes"].length > 0 && (
            <p className="mt-1 text-xs font-medium">Material wording change — never an exact match.</p>
          )}
        </div>
      )}
      {dim.dimension === "PROPOSITION" && item?.assessment && (
        <div className="mt-2 text-sm">
          <p><span className="font-medium">Supporting passage:</span>{" "}
            {item.assessment.supporting_passages.map((p) => p.quote).join(" ") || "—"}</p>
          {item.assessment.contradicting_passages.length > 0 && (
            <p className="mt-1"><span className="font-medium">Conflicting passage:</span>{" "}
              {item.assessment.contradicting_passages.map((p) => p.quote).join(" ")}</p>
          )}
          {item.assessment.qualifications.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-xs">{item.assessment.qualifications.map((q, i) => <li key={i}>{q}</li>)}</ul>
          )}
          <p className="mt-1 text-xs text-[var(--ink-secondary)]">
            Origin: {item.assessment.origin_label || "unknown"}
            {item.assessment.method.includes("llm") ? " · AI-assisted, reviewable" : " · deterministic rules"}
          </p>
        </div>
      )}
      {dim.dimension === "TRACEABILITY" && (
        <p className="mt-2 text-xs text-[var(--ink-secondary)]">
          Authority: {String((ev as Record<string, unknown>)["authority_id"] ?? "—")}
          {typeof ev["source_url"] === "string" && ev["source_url"] ? <> · <a className="underline" href={ev["source_url"] as string} target="_blank" rel="noreferrer">original source</a></> : null}
        </p>
      )}
    </section>
  );
}

export default function CheckDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<Awaited<ReturnType<typeof getCheck>> | null>(null);
  const [action, setAction] = useState("accept");
  const [note, setNote] = useState("");
  const [reviews, setReviews] = useState<{ action: string; note: string; dimension: string | null; created_at: string | null }[]>([]);
  const [versions, setVersions] = useState<{ version_number: number; overall_status: string; trigger: string; created_at: string | null }[]>([]);
  const [rerunDims, setRerunDims] = useState<string[]>([]);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [d, r, v] = await Promise.all([getCheck(id), reviewHistory(id), versionHistory(id)]);
    setDetail(d); setReviews(r.decisions); setVersions(v.versions);
  }, [id]);
  useEffect(() => { load().catch((e) => setErr(e instanceof Error ? e.message : "Load failed.")); }, [load]);

  async function doReview() {
    if (busy || !detail) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await reviewCheck(id, { action, note });
      setMsg(`Review recorded: ${r.decision.action}. Automated results preserved.`);
      setNote(""); await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Review failed."); }
    setBusy(false);
  }

  async function doRerun() {
    if (busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await rerunCheck(id, rerunDims);
      setMsg(`Rerun complete: version ${r.run.version}, ${r.run.overall_status}.`);
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Rerun failed."); }
    setBusy(false);
  }

  function toggleDim(d: string) {
    setRerunDims((p) => (p.includes(d) ? p.filter((x) => x !== d) : [...p, d]));
  }

  if (!detail && !err) return <Shell><p className="text-sm" aria-busy="true">Loading check…</p></Shell>;
  if (!detail) return <Shell><p className="text-sm"><Link className="underline" href="/citations">← Back to Citation Lab</Link></p><p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err || "Could not load this check."}</p></Shell>;
  const c = detail.check;

  return (
    <Shell>
      <p className="text-sm"><Link className="underline" href="/citations">← Back to Citation Lab</Link>{c.case_id && <span> · <Link className="underline" href={`/cases/${c.case_id}/citations`}>Back to case checks</Link></span>}</p>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <h1 className="font-serif text-3xl">Citation check</h1>
        <Tone tone={overallTone(c.overall_status)} label={c.overall_status} />
        {c.fixture_backed && <Tone tone="verified-limited" label="fixture-backed" />}
      </div>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">
        {detail.submitted.text.slice(0, 160) || `${c.authority_kind} citation`} · version {c.version_number} · review: {c.review_status}
      </p>
      {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}
      {msg && <p role="status" className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}

      {detail.items.map((item) => (
        <div key={item.id} className="mt-4">
          {detail.items.length > 1 && (
            <h2 className="font-serif text-xl">Citation {item.item_index + 1} — {item.overall_status}</h2>
          )}
          <div className="mt-2 grid gap-3">
            {DIMENSIONS.map((d) => {
              const row = item.dimensions.find((x) => x.dimension === d);
              if (!row) return null;
              return <DimensionSection key={d} dim={row} item={item} />;
            })}
          </div>
        </div>
      ))}

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <section aria-label="Human review" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Human review</h2>
          <div className="mt-2 grid gap-2">
            <label className="grid gap-1 text-sm font-medium">Decision
              <select aria-label="Review decision" className={inputCls} value={action} onChange={(e) => setAction(e.target.value)}>
                <option value="accept">Accept</option><option value="reject">Reject</option>
                <option value="correct">Correct</option><option value="needs_research">Needs research</option>
              </select>
            </label>
            <label className="grid gap-1 text-sm font-medium">Note
              <textarea aria-label="Review note" className={inputCls} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div><Button onClick={doReview} disabled={busy}>Record decision</Button></div>
            <ul className="mt-1 grid gap-1 text-xs">
              {reviews.map((r, i) => <li key={i}>{r.action}{r.dimension ? ` · ${r.dimension}` : ""} — {r.note || "no note"} ({r.created_at ?? "?"})</li>)}
            </ul>
            {reviews.length === 0 && <p className="text-xs text-[var(--ink-secondary)]">No human decisions yet.</p>}
          </div>
        </section>
        <section aria-label="Rerun dimensions" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">Re-run</h2>
          <div className="mt-2 grid gap-1 text-sm">
            {DIMENSIONS.map((d) => (
              <label key={d} className="flex items-center gap-2">
                <input type="checkbox" checked={rerunDims.includes(d)} onChange={() => toggleDim(d)} /> {d}
              </label>
            ))}
          </div>
          <div className="mt-2"><Button onClick={doRerun} disabled={busy} variant="secondary">
            {rerunDims.length === 0 ? "Re-run all" : `Re-run ${rerunDims.length}`}
          </Button></div>
          <p className="mt-1 text-xs text-[var(--ink-secondary)]">Untouched dimensions carry forward, labelled. History is immutable.</p>
        </section>
        <section aria-label="Version history" className="rounded-[var(--radius-card)] border p-4">
          <h2 className="font-serif text-lg">History</h2>
          <ul className="mt-2 grid gap-1 text-sm">
            {versions.map((v) => <li key={v.version_number}>v{v.version_number} — {v.overall_status} ({v.trigger})</li>)}
          </ul>
          <div className="mt-3 grid gap-2">
            <CandidateActions id={id} />
            <CaseActions id={id} caseId={c.case_id} />
          </div>
        </section>
      </div>
      <p className="mt-6 text-xs text-[var(--ink-secondary)]">{CITATION_DISCLAIMER}</p>
    </Shell>
  );
}

function CaseActions({ id, caseId }: { id: string; caseId: string | null }) {
  const [target, setTarget] = useState(caseId ?? "");
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  async function link() {
    try { await linkCheck(id, target.trim() || null); setMsg(target.trim() ? "Linked to case." : "Unlinked."); }
    catch (e) { setErr(e instanceof Error ? e.message : "Failed."); }
  }
  async function save() {
    if (!target.trim()) { setErr("Enter a case id first."); return; }
    try {
      const r = await saveCheckAuthority(id, target.trim());
      setMsg(r.duplicate ? "Authority already saved for this case." : `Saved (${r.check_status}). External authority only — not endorsement.`);
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed."); }
  }
  return (
    <div className="grid gap-2 text-sm">
      <label className="grid gap-1">Case id
        <input aria-label="Case id" className={inputCls} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="case id" />
      </label>
      <div className="flex gap-2">
        <Button onClick={link} variant="secondary">Link case</Button>
        <Button onClick={save} variant="secondary">Save authority</Button>
      </div>
      {msg && <p role="status" className="text-xs">{msg}</p>}
      {err && <p role="alert" className="text-xs text-[var(--status-contradicted)]">{err}</p>}
    </div>
  );
}

function CandidateActions({ id }: { id: string }) {
  const [cands, setCands] = useState<{ item_id: string; status: string; selected: Record<string, unknown> | null; candidates: Record<string, unknown>[] }[] | null>(null);
  const [err, setErr] = useState("");
  async function show() {
    try { setCands((await getCandidates(id)).items); }
    catch (e) { setErr(e instanceof Error ? e.message : "Failed."); }
  }
  if (!cands) return <><Button onClick={show} variant="secondary">View authority candidates</Button>{err && <p className="text-xs text-[var(--status-contradicted)]">{err}</p>}</>;
  return (
    <div className="text-sm">
      {cands.map((c) => (
        <div key={c.item_id} className="mt-1 rounded border p-2">
          <p className="text-xs">Resolution: {c.status} — nothing is auto-substituted.</p>
          <ul className="mt-1 grid gap-1 text-xs">
            {c.candidates.map((a, i) => <li key={i}>{String(a["case_title"] ?? a["title"] ?? "authority")} · {String(a["court"] ?? "")}</li>)}
          </ul>
          {c.candidates.length === 0 && <p className="text-xs">No candidates in the corpus.</p>}
        </div>
      ))}
    </div>
  );
}
