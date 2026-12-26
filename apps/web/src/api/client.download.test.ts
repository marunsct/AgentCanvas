// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiDownload, apiFetch, downloadName } from "./client";

const fetchMock = vi.fn();
const clicked: { name: string; href: string }[] = [];

beforeEach(() => {
  clicked.length = 0;
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { clicked.push({ name: this.download, href: this.href }); });
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("the name of a downloaded file", () => {
  it("is the real one, not the ASCII one beside it", () => {
    expect(downloadName(`attachment; filename="Umsatze.csv"; filename*=UTF-8''Ums%C3%A4tze.csv`)).toBe("Umsätze.csv");
    expect(downloadName("attachment; filename*=UTF-8''Q1%3B%20results.csv")).toBe("Q1; results.csv");
    expect(downloadName('attachment; filename="export.zip"')).toBe("export.zip");
    expect(downloadName("attachment; filename=export.zip")).toBe("export.zip");
    expect(downloadName(`attachment; filename="a.csv"; filename*=UTF-8''%E4.csv`)).toBe("a.csv"); // not UTF-8
    expect(downloadName("attachment")).toBeNull();
    expect(downloadName(null)).toBeNull();
  });
});

describe("downloading", () => {
  it("saves the file under the server's name, else the page's, and leaves nothing on the page", async () => {
    fetchMock.mockResolvedValueOnce(new Response("a", { headers: { "content-disposition": 'attachment; filename="t.csv"' } }));
    await apiDownload("/tables/t1/csv", "table.csv");
    fetchMock.mockResolvedValueOnce(new Response("a"));
    await apiDownload("/x", "fallback.zip", { only: ["a"] });
    expect(clicked).toEqual([{ name: "t.csv", href: "blob:x" }, { name: "fallback.zip", href: "blob:x" }]);
    expect(document.querySelectorAll("a")).toHaveLength(0);
    expect(fetchMock.mock.calls.map(([url, init]) => [url, init.method, init.body])).toEqual([
      ["/api/v1/tables/t1/csv", undefined, undefined], ["/api/v1/x", "POST", '{"only":["a"]}'],
    ]);
  });

  it("throws the server's reason instead of saving its error as the file", async () => {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ detail: "fix the workflow first" }), { status: 422 }));
    await expect(apiDownload("/x", "x.zip")).rejects.toMatchObject({ status: 422, message: "fix the workflow first" });
    expect(clicked).toEqual([]);
  });
});

describe("a refused request", () => {
  it.each([400, 403, 409, 413, 428, 429, 500, 503])("%i keeps its status and the server's words, once", async (status) => {
    fetchMock.mockImplementation(async () => new Response(JSON.stringify({ title: "T", detail: `why ${status}` }), { status }));
    await expect(apiFetch("/x", { method: "POST", json: {} })).rejects.toMatchObject({ status, message: `why ${status}` });
    expect(fetchMock).toHaveBeenCalledTimes(1); // a change is never sent twice by itself
  });

  it("falls back to the title, then to the status", async () => {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ title: "Conflict" }), { status: 409 }));
    await expect(apiFetch("/x")).rejects.toThrow("Conflict");
    fetchMock.mockResolvedValueOnce(new Response("", { status: 502 }));
    await expect(apiFetch("/x")).rejects.toThrow("HTTP 502");
  });

  it("carries the version a change was made to, and the body's type only with a body", async () => {
    fetchMock.mockImplementation(async () => new Response(null, { status: 204 }));
    await apiFetch("/x", { method: "PUT", json: { a: 1 }, version: 0 });
    await apiFetch("/x");
    const headers = fetchMock.mock.calls.map(([, init]) => init.headers as Headers);
    expect(headers.map((h) => [h.get("if-match"), h.get("content-type")])).toEqual([['"0"', "application/json"], [null, null]]);
  });

  it("lost on the way says so in the page's words, wherever its message is shown", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e: Error = await apiFetch("/x").then(() => null, (x) => x);
    expect(e).toBeInstanceOf(TypeError);
    expect(e.message).toBe("the API cannot be reached — is the server running?");
    expect(e.cause).toMatchObject({ message: "Failed to fetch" });
  });

  it("given up by the page stays an abort", async () => {
    fetchMock.mockImplementation((_url, init) => new Promise((_r, no) => init.signal.addEventListener("abort", () => no(init.signal.reason))));
    const ctrl = new AbortController();
    const asked = apiFetch("/x", { signal: ctrl.signal });
    ctrl.abort();
    await expect(asked).rejects.toMatchObject({ name: "AbortError" });
  });
});
