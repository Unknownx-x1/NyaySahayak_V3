// Case-aware Q&A client helpers. Server data is source of truth; these map codes to UI.
import { api } from "./api";

export type Citation = {
  id: string; chunk_id: string; document_id: string; document_name: string;
  page_number: number | null; supporting_text?: string; quote_text?: string;
  retrieval_method: string; supports_points: number[];
};

export function citationQuote(citation: Pick<Citation, "supporting_text" | "quote_text">) {
  return citation.supporting_text?.trim() || citation.quote_text?.trim() || "";
}
export type Answer = {
  answer: string; key_points: string[]; citations: Citation[]; limitations: string[];
  epistemic_notes: string[]; insufficient_evidence: boolean;
};
export type ChatMessage = {
  id: string; conversation_id: string; role: "user" | "assistant"; content: string;
  answer: Answer; sources: { candidates?: unknown[]; debug?: unknown; engine?: string };
  model: string; index_version: number; stale: boolean; created_at: string | null;
};
export type Conversation = {
  id: string; case_id: string; title: string; messages: number; index_version: number;
  created_at: string | null; updated_at: string | null;
};
export type IndexStatus = {
  version: number; documents: number; chunks: number; embedded: number;
  per_document: { document_id: string; filename: string; processing_status: string; chunks: number; embedded: boolean | number; indexed: boolean }[];
};

export async function listConversations(caseId: string) {
  return api<{ total: number; conversations: Conversation[] }>(`/cases/${caseId}/conversations`);
}
export async function createConversation(caseId: string, title: string) {
  return api<{ conversation: Conversation }>(`/cases/${caseId}/conversations`, { method: "POST", body: JSON.stringify({ title }) });
}
export async function renameConversation(convId: string, title: string) {
  return api<{ conversation: Conversation }>(`/conversations/${convId}`, { method: "PATCH", body: JSON.stringify({ title }) });
}
export async function deleteConversation(convId: string) {
  return api<{ deleted: boolean }>(`/conversations/${convId}`, { method: "DELETE" });
}
export async function listMessages(convId: string) {
  return api<{ total: number; messages: ChatMessage[]; index_version: number }>(`/conversations/${convId}/messages`);
}
export async function askQuestion(convId: string, question: string) {
  return api<{ message: ChatMessage }>(`/conversations/${convId}/messages`, { method: "POST", body: JSON.stringify({ question }) });
}
export async function getIndexStatus(caseId: string) {
  return api<IndexStatus>(`/cases/${caseId}/index/status`);
}
export async function requestReindex(caseId: string) {
  return api<{ queued: unknown[]; inline: unknown[]; status: IndexStatus }>(`/cases/${caseId}/index`, { method: "POST" });
}

/** Deep link to a cited document page (the document view honours ?page=N on load). */
export function citationHref(caseId: string, c: Pick<Citation, "document_id" | "page_number">) {
  const p = c.page_number ?? 1;
  return `/cases/${caseId}/documents/${c.document_id}?page=${p}`;
}

/** Blank answer for optimistic/error states — never presented as a real response. */
export function emptyAnswer(): Answer {
  return { answer: "", key_points: [], citations: [], limitations: [], epistemic_notes: [], insufficient_evidence: true };
}
