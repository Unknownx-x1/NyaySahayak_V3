"use client";
import Link from "next/link"; import { useParams } from "next/navigation"; import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@nyaysahayak/ui"; import { Shell } from "@/components/shell";
import { api, type CaseItem } from "@/lib/api";
import { askQuestion, citationHref, createConversation, deleteConversation, emptyAnswer, getIndexStatus, listConversations, listMessages, renameConversation, requestReindex, type Answer, type ChatMessage, type Conversation, type IndexStatus } from "@/lib/rag";

const EXAMPLES = [
  "Summarize this case.",
  "What are the plaintiff's main allegations?",
  "What does the defendant dispute?",
  "What evidence supports each claim?",
  "Identify potential inconsistencies.",
  "Show the important dates.",
];

export default function ChatPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<CaseItem | null>(null);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [index, setIndex] = useState<IndexStatus | null>(null);
  const [indexVersion, setIndexVersion] = useState(0);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [loading, setLoading] = useState(true);
  const bottom = useRef<HTMLDivElement>(null);

  const loadConvs = useCallback(async () => {
    const [caseR, convR, idxR] = await Promise.all([
      api<{ case: CaseItem }>(`/cases/${id}`),
      listConversations(id),
      getIndexStatus(id),
    ]);
    setC(caseR.case); setConvs(convR.conversations); setIndex(idxR); setIndexVersion(idxR.version ?? 0);
    return convR.conversations;
  }, [id]);

  useEffect(() => {
    loadConvs().then((list) => { if (list[0]) { setActive(list[0].id); } setLoading(false); }).catch((x) => { setErr(x.message); setLoading(false); });
  }, [loadConvs]);

  useEffect(() => {
    if (!active) { setMsgs([]); return; }
    listMessages(active).then((r) => { setMsgs(r.messages); setIndexVersion(r.index_version); }).catch((x) => setErr(x.message));
  }, [active]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, busy]);

  async function newConversation(): Promise<string> {
    const r = await createConversation(id, q.trim().slice(0, 60) || "New conversation");
    setConvs((prev) => [r.conversation, ...prev]);
    setActive(r.conversation.id); setMsgs([]);
    return r.conversation.id;
  }

  async function ask(retryOf?: string) {
    const question = (retryOf ?? q).trim();
    if (!question || busy) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const convId = active ?? await newConversation();
      const optimistic: ChatMessage = { id: `local-${Date.now()}`, conversation_id: convId, role: "user", content: question, answer: emptyAnswer(), sources: {}, model: "", index_version: indexVersion, stale: false, created_at: null };
      setMsgs((prev) => [...prev, optimistic]);
      setQ("");
      const r = await askQuestion(convId, question);
      setMsgs((prev) => [...prev.filter((m) => m.id !== optimistic.id),
        { ...optimistic, id: `local-q-${Date.now()}`, content: question }, r.message]);
      loadConvs().catch(() => {});
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not get an answer.");
      setMsgs((prev) => prev.filter((m) => !m.id.startsWith("local-")));
    } finally { setBusy(false); }
  }

  async function reindex() {
    setErr(""); setMsg("");
    try {
      const r = await requestReindex(id);
      const st = r.status;
      setIndex(st); setIndexVersion(st.version);
      setMsg(`Index refreshed: ${st.chunks} chunks across ${st.documents} document(s) (index v${st.version}). Earlier answers may show a stale-snapshot notice.`);
    } catch (x) { setErr(x instanceof Error ? x.message : "Reindex failed."); }
  }

  async function rename(convId: string, title: string) {
    const next = window.prompt("Rename conversation", title);
    if (!next || next === title) return;
    try { const r = await renameConversation(convId, next); setConvs((prev) => prev.map((c) => c.id === convId ? r.conversation : c)); }
    catch (x) { setErr(x instanceof Error ? x.message : "Rename failed."); }
  }

  async function remove(convId: string) {
    if (!confirm("Delete this conversation and its answers?")) return;
    try {
      await deleteConversation(convId);
      setConvs((prev) => prev.filter((c) => c.id !== convId));
      if (active === convId) { const rest = convs.filter((c) => c.id !== convId); setActive(rest[0]?.id ?? null); }
    } catch (x) { setErr(x instanceof Error ? x.message : "Delete failed."); }
  }

  return <Shell>
    <nav aria-label="Case sections" className="flex gap-2 border-b border-[var(--line-default)] pb-2 text-sm">
      <Link className="underline" href={`/cases/${id}`}>Overview</Link>
      <Link className="underline" href={`/cases/${id}/documents`}>Documents</Link>
      <Link className="underline" href={`/cases/${id}/intelligence`}>Intelligence</Link>
      <Link className="underline" href={`/cases/${id}/graph`}>Case Graph</Link>
      <Link className="underline" href={`/cases/${id}/evidence`}>Evidence</Link>
      <Link className="underline" href={`/cases/${id}/timeline`}>Timeline</Link>
      <span aria-current="page" className="font-medium text-[var(--accent-primary)]">Ask Case</span>
      <Link className="underline" href={`/cases/${id}/arena`}>Courtroom Arena</Link>
    </nav>
    <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
      <div><h1 className="font-serif text-4xl">Ask this case</h1>
        {c && <p className="mt-1 font-mono text-xs text-[var(--accent-copper-ink)]">{c.title}</p>}</div>
      <div className="text-right text-xs text-[var(--ink-secondary)]">
        {index
          ? <p>Index v{index.version} · {index.chunks} chunks · {index.embedded} embedded · {index.documents} document(s)</p>
          : <p>Loading index status…</p>}
        <Button variant="secondary" onClick={reindex}>Refresh index</Button>
      </div>
    </div>
    {msg && <p className="mt-3 text-sm text-[var(--status-verified)]">{msg}</p>}
    {err && <p role="alert" className="mt-3 text-sm text-[var(--status-contradicted)]">{err}</p>}

    {loading ? <p className="mt-6 text-sm" aria-busy="true">Loading conversations…</p> : (
      <div className="mt-6 grid gap-6 lg:grid-cols-[240px_1fr]">
        <aside aria-label="Conversations" className="lg:sticky lg:top-4 lg:self-start">
          <Button onClick={() => { setActive(null); setMsgs([]); setQ(""); }}>New conversation</Button>
          {convs.length === 0 && <p className="mt-3 text-sm text-[var(--ink-secondary)]">No conversations yet. Ask a question to start one.</p>}
          <ul className="mt-3 grid gap-1">
            {convs.map((cv) => (
              <li key={cv.id} className={`rounded-[var(--radius-control)] border px-2 py-1.5 text-sm ${active === cv.id ? "border-[var(--accent-primary)] bg-[var(--surface-sunken)]" : "border-transparent hover:bg-[var(--surface-sunken)]"}`}>
                <button className="block w-full truncate text-left font-medium" onClick={() => setActive(cv.id)} aria-current={active === cv.id ? "true" : undefined}>{cv.title}</button>
                <p className="mt-0.5 flex justify-between text-xs text-[var(--ink-secondary)]">
                  <span>{cv.messages} message(s)</span>
                  <span><button className="underline" onClick={() => rename(cv.id, cv.title)}>Rename</button>{" · "}<button className="underline" onClick={() => remove(cv.id)}>Delete</button></span>
                </p>
              </li>))}
          </ul>
        </aside>

        <section aria-label="Answers">
          {msgs.length === 0 && !busy && (
            <div className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
              <h2 className="font-semibold">Try asking</h2>
              <p className="mt-1 text-xs text-[var(--ink-secondary)]">Example prompts — answers cite only your uploaded case material.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {EXAMPLES.map((e) => <button key={e} className="rounded-[var(--radius-control)] border border-[var(--line-default)] bg-white px-3 py-1.5 text-sm hover:bg-[var(--surface-sunken)]" onClick={() => { setQ(e); }}>{e}</button>)}
              </div>
            </div>)}
          <ol className="grid gap-4">
            {msgs.map((m, i) => m.role === "user"
              ? <li key={m.id} className="justify-self-end rounded-[var(--radius-card)] bg-[var(--accent-primary)] px-4 py-2 text-sm text-white">{m.content}</li>
              : <AnswerCard key={m.id} caseId={id} m={m} onRetry={() => ask(lastQuestion(msgs, i))} />)}
          </ol>
          {busy && <p className="mt-3 text-sm" aria-busy="true" aria-live="polite">Searching the case record and composing a grounded answer…</p>}
          <div ref={bottom} />
          <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(); }}>
            <label className="sr-only" htmlFor="ask-q">Ask about this case</label>
            <textarea id="ask-q" rows={2} value={q} onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } }}
              placeholder="Ask about allegations, parties, dates, evidence, provisions…"
              className="w-full rounded-[var(--radius-control)] border border-[var(--line-default)] bg-white px-3 py-2 text-sm" />
            <Button disabled={busy || !q.trim()} type="submit">Ask</Button>
          </form>
          <p className="mt-3 text-xs text-[var(--ink-secondary)]">Answers quote only the uploaded case record and validated extraction. They are research assistance, not legal advice — verify citations before relying on them.</p>
        </section>
      </div>)}
  </Shell>;
}

/** The user question an assistant message answers: nearest preceding user message. */
function lastQuestion(msgs: ChatMessage[], at: number) {
  for (let i = at - 1; i >= 0; i--) {
    const m = msgs[i];
    if (m && m.role === "user") return m.content;
  }
  return "";
}

function AnswerCard({ caseId, m, onRetry }: { caseId: string; m: ChatMessage; onRetry: () => void }) {
  const ans: Answer = m.answer ?? emptyAnswer();
  const [copied, setCopied] = useState(false);
  async function copy() {
    const text = `${ans.answer}\n\n${ans.key_points.map((k, i) => `${i + 1}. ${k}`).join("\n")}`;
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { /* clipboard unavailable */ }
  }
  return <li className="rounded-[var(--radius-card)] border border-[var(--line-default)] bg-[var(--surface-raised)] p-4">
    {m.stale && <p role="note" className="mb-2 rounded-[var(--radius-control)] border border-[var(--line-default)] bg-[var(--surface-sunken)] px-2 py-1 text-xs">Based on an older index snapshot (v{m.index_version}). The index has since changed — verify against the current record.</p>}
    {ans.insufficient_evidence ? (
      <div><p className="font-medium">Not established by the available documents.</p>
        <p className="mt-1 text-sm">{ans.answer}</p>
        {ans.limitations.map((l, i) => <p key={i} className="mt-1 text-xs text-[var(--ink-secondary)]">{l}</p>)}
        <Button variant="secondary" onClick={onRetry}>Retry</Button></div>
    ) : (<>
      <p className="text-[15px] leading-7">{ans.answer}</p>
      {ans.key_points.length > 0 && <ul className="mt-3 grid gap-1.5">{ans.key_points.map((k, i) => <li key={i} className="border-l-2 border-[var(--accent-copper-ink)] pl-3 text-sm">{k}</li>)}</ul>}
      {ans.citations.length > 0 && <section aria-label="Sources" className="mt-4"><h3 className="text-xs font-semibold uppercase tracking-widest">Sources</h3>
        <ol className="mt-2 grid gap-2">{ans.citations.map((ct, i) => (
          <li key={ct.id || i} className="rounded-[var(--radius-control)] border border-[var(--line-default)] bg-white p-2.5 text-sm">
            <p className="font-mono text-xs text-[var(--accent-copper-ink)]">[{i + 1}] {ct.document_name} · p.{ct.page_number ?? "—"}{ct.retrieval_method ? ` · ${ct.retrieval_method}` : ""}</p>
            <blockquote className="mt-1 border-l-2 border-[var(--line-default)] pl-2 text-[13px] italic">“{ct.quote_text}”</blockquote>
            <p className="mt-1 text-xs"><Link className="underline" href={citationHref(caseId, ct)}>Open document at page {ct.page_number ?? 1}</Link></p>
          </li>))}</ol></section>}
      {ans.epistemic_notes.length > 0 && <ul className="mt-3 grid gap-1">{ans.epistemic_notes.map((n, i) => <li key={i} className="text-xs text-[var(--ink-secondary)]">◦ {n}</li>)}</ul>}
      {ans.limitations.length > 0 && <ul className="mt-1 grid gap-1">{ans.limitations.map((n, i) => <li key={i} className="text-xs text-[var(--ink-secondary)]">◦ {n}</li>)}</ul>}
      <div className="mt-3 flex items-center gap-3 text-xs text-[var(--ink-secondary)]">
        <span>{m.model === "extractive_v1" || m.model.startsWith("extractive") ? "Extractive summary — no language model" : `Answered by ${m.model}`}</span>
        <button className="underline" onClick={copy}>{copied ? "Copied" : "Copy answer"}</button>
        <button className="underline" onClick={onRetry}>Retry</button>
      </div>
    </>)}
  </li>;
}
