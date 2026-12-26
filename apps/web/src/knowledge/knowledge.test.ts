import { describe, expect, it } from "vitest";
import { checkFiles, chunkingLabel, citation, crawlSummary, embeddingLabel, latestFailure, NAME_PATTERN, suggestName } from "./knowledge";

describe("knowledge helpers (S24)", () => {
  it("suggests names the server accepts", () => {
    expect(suggestName("HR Handbook 2026!")).toBe("hr-handbook-2026");
    expect(NAME_PATTERN.test(suggestName("  Product docs "))).toBe(true);
    expect(NAME_PATTERN.test("Bad Name")).toBe(false);
    for (const typed of ["_drafts", "- _2026 plans", "Ä-Team", "x".repeat(80)]) expect(suggestName(typed), typed).toMatch(NAME_PATTERN); // "_drafts" left Create dead, with no reason
  });

  it("drops a trailing dash, so the page keeps what was typed and names it only when sending", () => {
    expect(suggestName("hr ")).toBe("hr"); // applied per keystroke, "hr handbook" could never be typed
    expect(suggestName("hr handbook")).toBe("hr-handbook");
  });

  it("refuses unknown types and big files before uploading", () => {
    const { ok, refused } = checkFiles([
      { name: "guide.PDF", size: 10 },
      { name: "tool.exe", size: 10 },
      { name: "huge.txt", size: 30 * 1024 * 1024 },
      { name: "README", size: 10 },
    ]);
    expect(ok).toEqual([0]);
    // pictures go to the server, which reads them with OCR where it has it
    expect(checkFiles(["scan.png", "a.jpg", "a.jpeg", "a.tif", "a.tiff", "a.bmp", "a.webp"].map((name) => ({ name, size: 10 }))).refused).toEqual([]);
    expect(refused).toEqual(["tool.exe: not a supported file type", "huge.txt: larger than 20 MB", "README: not a supported file type"]);
  });

  it("reads citations and settings", () => {
    expect(citation({ cite: 2, title: "Travel", page: 3, heading: "Flights" })).toBe("[2] Travel, Flights, page 3");
    expect(citation({ cite: 1, title: null, page: null, heading: null })).toBe("[1] untitled");
    expect(chunkingLabel({ chunking: { strategy: "fixed", size: 400, overlap: 50 } })).toBe("Fixed size, about 400 characters (overlap 50)");
    expect(chunkingLabel({ chunking: { strategy: "markdown", size: 800, overlap: 100 } })).toBe("By heading, about 800 characters");
    expect(embeddingLabel({ embedding: { model: "builtin" } })).toBe("Built-in (offline)");
    expect(embeddingLabel({ embedding: { model: "openai:text-embedding-3-small" } })).toBe("openai:text-embedding-3-small");
  });
});

describe("re-crawl summary (G-6)", () => {
  it("names what changed and what failed, and says so before the first fetch", () => {
    expect(crawlSummary(null)).toBe("Not fetched yet.");
    const last = { at: "2026-10-29T10:00:00Z", added: 1, updated: 2, removed: 0, unchanged: 3, failed: [{ url: "u", error: "HTTP 404" }] };
    expect(crawlSummary(last)).toBe("2 updated, 1 added, 3 unchanged; 1 page failed");
    expect(crawlSummary({ ...last, updated: 0, added: 0, failed: [] })).toBe("3 unchanged");
  });

  it("shows an action's error until a later action succeeds", () => {
    const at = (submittedAt: number, ok: boolean) => ({ submittedAt, isSuccess: ok, isError: !ok, error: ok ? null : `failed ${submittedAt}` });
    expect(latestFailure([at(1, false)])).toBe("failed 1");
    expect(latestFailure([at(1, false), at(2, true)])).toBeNull(); // the upload failed, the next page went in
    expect(latestFailure([at(2, true), at(3, false)])).toBe("failed 3");
    expect(latestFailure([at(1, false), at(4, false), at(2, true)])).toBe("failed 4");
    expect(latestFailure([{ submittedAt: 0, isSuccess: false, isError: false, error: null }])).toBeNull(); // never run
  });
});

describe("syncSummary (COMP-6)", () => {
  const base = { added: 0, updated: 0, removed: 0, unchanged: 4, skipped: 0, failed: [], more: false, error: null };
  it("says what a sync did, what failed, and when it goes on next time", async () => {
    const { syncSummary } = await import("./knowledge");
    expect(syncSummary(null)).toBe("Not synced yet.");
    expect(syncSummary(base)).toBe("4 unchanged");
    expect(syncSummary({ ...base, added: 2, more: true, failed: [{ name: "a", error: "b" }] })).toBe("2 added, 4 unchanged; 1 file failed; more at the next sync");
    expect(syncSummary({ ...base, error: "connect the service connection" })).toBe("Stopped: connect the service connection");
  });
});
