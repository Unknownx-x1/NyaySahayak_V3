import { describe, expect, it } from "vitest";
import { citationHref, citationQuote, emptyAnswer } from "./rag";

describe("rag helpers", () => {
  it("uses the quote returned by Ask Case and supports stored citation rows", () => {
    expect(citationQuote({ supporting_text: " Payment on 5 February. " })).toBe("Payment on 5 February.");
    expect(citationQuote({ quote_text: "Stored quote." })).toBe("Stored quote.");
    expect(citationQuote({ supporting_text: " " })).toBe("");
  });
  it("builds citation deep links defaulting to page 1", () => {
    expect(citationHref("c1", { document_id: "d9", page_number: 4 })).toBe("/cases/c1/documents/d9?page=4");
    expect(citationHref("c1", { document_id: "d9", page_number: null })).toBe("/cases/c1/documents/d9?page=1");
  });
  it("empty answer is marked insufficient with no citations", () => {
    const a = emptyAnswer();
    expect(a.insufficient_evidence).toBe(true);
    expect(a.citations).toEqual([]);
  });
});
