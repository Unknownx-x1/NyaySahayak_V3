const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
function csrf(): string {
  if (typeof document === "undefined") return "";
  return document.cookie.split("; ").find((c) => c.startsWith("csrf_token="))?.split("=")[1] ?? "";
}
export const API_BASE = BASE;
export function fileUrl(path: string) { return `${BASE}/api/v1${path}`; } // backend-served, cookie-authorized (preview/download/iframe)
export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }
export async function apiForm<T>(path: string, form: FormData): Promise<T> {
  const doFetch = () => fetch(`${BASE}/api/v1${path}`, { method: "POST", credentials: "include", headers: { "X-CSRF-Token": csrf() }, body: form });
  let res = await doFetch();
  if (res.status === 401) {
    const r = await fetch(`${BASE}/api/v1/auth/refresh`, { method: "POST", credentials: "include" });
    if (r.ok) res = await doFetch();
  }
  if (!res.ok) { const b = await res.json().catch(() => ({})); throw new ApiError(res.status, (b as { error?: { message?: string } }).error?.message ?? `Request failed (${res.status})`); }
  return res.json() as Promise<T>;
}
export function uploadWithProgress<T>(path: string, form: FormData, onProgress: (pct: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}/api/v1${path}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-CSRF-Token", csrf());
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) { try { resolve(JSON.parse(xhr.responseText) as T); } catch { reject(new ApiError(xhr.status, "Invalid server response.")); } }
      else { try { const b = JSON.parse(xhr.responseText) as { error?: { message?: string } }; reject(new ApiError(xhr.status, b.error?.message ?? `Upload failed (${xhr.status})`)); } catch { reject(new ApiError(xhr.status, `Upload failed (${xhr.status})`)); } }
    };
    xhr.onerror = () => reject(new ApiError(0, "Network error during upload."));
    xhr.send(form);
  });
}
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const doFetch = () => fetch(`${BASE}/api/v1${path}`, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...(init.method && init.method !== "GET" ? { "X-CSRF-Token": csrf() } : {}), ...(init.headers ?? {}) } });
  let res = await doFetch();
  if (res.status === 401 && !path.startsWith("/auth/")) {
    const r = await fetch(`${BASE}/api/v1/auth/refresh`, { method: "POST", credentials: "include" });
    if (r.ok) res = await doFetch();
  }
  if (!res.ok) { const b = await res.json().catch(() => ({})); throw new ApiError(res.status, (b as { error?: { message?: string } }).error?.message ?? `Request failed (${res.status})`); }
  return res.json() as Promise<T>;
}
export type User = { id: string; email: string; name: string };
export type Org = { id: string; name: string; role?: string };
export type CaseItem = { id: string; organization_id: string; title: string; case_number: string; case_type: string; status: string; jurisdiction: string; court: string; description: string; updated_at: string | null };
export type Party = { id: string; name: string; party_type: string; contact: string; notes: string };
export type DocItem = { id: string; case_id: string; organization_id: string; original_filename: string; mime_type: string; file_extension: string; file_size: number; sha256_checksum: string; document_category: string; page_count: number; processing_status: string; processing_error: string; duplicate?: boolean; created_at: string | null; processed_at: string | null };
export type DocPage = { page_number: number; extracted_text: string; extraction_method: string; ocr_confidence: number | null; processing_status: string; error_message: string };
export type IntelRun = { id: string; status: string; engine: string; stats?: Record<string, unknown>; error_message?: string; created_at: string | null; completed_at: string | null };
export type IntelItem = { id: string; document_id: string; page_number: number | null; quote_text: string; extraction_method: string; confidence: number; review_status: string; reviewed_by: string | null; reviewed_at: string | null; reviewer_note: string; corrected_field: string; corrected_text: string; extraction_run_id: string; created_at: string | null; [k: string]: unknown };
export type IntelSummary = { documents_total: number; documents_extracted: number; runs_total: number; totals: Record<string, number>; pending_reviews: number; per_document: { document_id: string; filename: string; run: IntelRun | null; counts: Record<string, number> }[] };
