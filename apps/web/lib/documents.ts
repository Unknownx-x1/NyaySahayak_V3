// Document workspace helpers. Server is the source of truth; these mirror its rules for instant feedback.
export const ALLOWED_EXTS = [".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png", ".tif", ".tiff"];
export const MAX_UPLOAD_MB = 25;
export const STATUS_META: Record<string, { label: string; tone: string }> = {
  UPLOADED: { label: "Uploaded", tone: "var(--ink-secondary)" },
  QUEUED: { label: "Queued", tone: "var(--ink-secondary)" },
  PROCESSING: { label: "Processing", tone: "var(--accent-primary)" },
  COMPLETED: { label: "Completed", tone: "var(--status-verified)" },
  PARTIALLY_COMPLETED: { label: "Partially completed", tone: "var(--status-disputed)" },
  FAILED: { label: "Failed", tone: "var(--status-contradicted)" },
};
export const METHOD_LABELS: Record<string, string> = {
  pdf_text: "PDF text", ocr_tesseract: "OCR · Tesseract", ocr_easyocr: "OCR · EasyOCR", ocr_fake: "OCR", docx: "DOCX", txt: "Text", none: "No extraction",
};
export function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
export function extOf(name: string) {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i).toLowerCase() : "";
}
export function validateFile(name: string, size: number): string | null {
  const ext = extOf(name);
  if (!ALLOWED_EXTS.includes(ext)) return `Unsupported file type '${ext || "(none)"}'. Allowed: ${ALLOWED_EXTS.join(", ")}`;
  if (size === 0) return "File is empty.";
  if (size > MAX_UPLOAD_MB * 1024 * 1024) return `File exceeds the ${MAX_UPLOAD_MB} MB limit.`;
  return null;
}
export const PROCESSING_STATES = Object.keys(STATUS_META);
export function statusMeta(status: string) { return STATUS_META[status] ?? { label: status, tone: "var(--ink-secondary)" }; }
export function methodLabel(method: string) { return METHOD_LABELS[method] ?? method; }
