import { describe, expect, it } from "vitest";
import { extOf, formatBytes, methodLabel, statusMeta, validateFile } from "./documents";

describe("validateFile", () => {
  it("accepts supported formats", () => {
    for (const n of ["a.pdf", "b.DOCX", "c.txt", "d.jpg", "e.jpeg", "f.png", "g.tif", "h.tiff"])
      expect(validateFile(n, 100)).toBeNull();
  });
  it("rejects executables and extensionless files", () => {
    expect(validateFile("evil.exe", 100)).toContain("Unsupported");
    expect(validateFile("noext", 100)).toContain("Unsupported");
  });
  it("rejects empty and oversized files", () => {
    expect(validateFile("a.txt", 0)).toContain("empty");
    expect(validateFile("a.pdf", 26 * 1024 * 1024)).toContain("25 MB");
  });
});

describe("statusMeta", () => {
  it("labels every pipeline state distinctly", () => {
    const labels = ["UPLOADED", "QUEUED", "PROCESSING", "COMPLETED", "PARTIALLY_COMPLETED", "FAILED"].map((s) => statusMeta(s).label);
    expect(new Set(labels).size).toBe(6);
    expect(statusMeta("COMPLETED").tone).toContain("verified");
    expect(statusMeta("FAILED").tone).toContain("contradicted");
  });
});

describe("helpers", () => {
  it("formats bytes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });
  it("extracts lowercase extensions and labels methods", () => {
    expect(extOf("Pleading.PDF")).toBe(".pdf");
    expect(methodLabel("pdf_text")).toBe("PDF text");
    expect(methodLabel("unknown-x")).toBe("unknown-x");
  });
});
