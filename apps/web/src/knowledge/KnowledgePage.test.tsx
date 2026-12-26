// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const recrawl = { every_hours: 24, sitemaps: ["https://example.org/sitemap.xml"], last: { at: "2026-10-29T10:00:00Z", added: 0, updated: 1, removed: 0, unchanged: 1, failed: [] } };
const kb = { id: "kb1", name: "docs", description: "", documents: 2, chunks: 4, version: 1, stale: false, chunking: {}, embedding: {}, recrawl };
const docs = [
  { id: "d1", name: "Old import", source: "url", url: "not a url", chunks: 2, characters: 10, created_at: "" },
  { id: "d2", name: "Guide", source: "url", url: "https://example.org/guide", chunks: 2, characters: 10, created_at: "" },
];
const apiFetch = vi.fn(async (path: string, _init?: unknown) =>
  path.endsWith("/documents") ? docs : path.endsWith("/knowledge") ? [kb] : []);
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch, SLOW_REQUEST_TIMEOUT_MS: 600_000 }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));

const { KnowledgePage } = await import("./KnowledgePage");
const { DialogHost } = await import("../ui/dialog");

afterEach(cleanup);

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><KnowledgePage /><DialogHost /></MemoryRouter></QueryClientProvider>);
}

describe("KnowledgePage (W-12)", () => {
  it("lists a document whose stored address is not a URL instead of failing the page", async () => {
    renderPage();
    expect(await screen.findByText("Old import")).toBeTruthy(); // `new URL` threw and took the page to the error boundary
    expect(screen.getByText("not a url").tagName).toBe("TD");
    expect(screen.getByRole("link", { name: "example.org" }).getAttribute("href")).toBe("https://example.org/guide");
  });

  it("shows the re-crawl schedule and last result, and changes or runs it", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter><KnowledgePage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByTestId("kb-crawl-last")).toHaveProperty("textContent", "Last: 1 updated, 1 unchanged");
    expect(screen.getByText(/Sitemaps: https:\/\/example.org\/sitemap.xml/)).toBeTruthy();
    const select = screen.getByLabelText("re-crawl interval") as HTMLSelectElement;
    expect(select.value).toBe("24");
    fireEvent.change(select, { target: { value: "168" } });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/recrawl", { method: "PUT", json: { every_hours: 168 } }));
    fireEvent.click(screen.getByRole("button", { name: "Fetch now" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/recrawl", { method: "POST" }));
  });

  it("offers the reranker, the unanswered questions, and a document's metadata once it is open", async () => {
    renderPage();
    expect((await screen.findByTestId("kb-rerank")).textContent).toContain("Off");
    expect(screen.getByTestId("kb-unanswered")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Guide" }));
    expect(screen.getByRole("button", { name: "Edit metadata" })).toBeTruthy();
  });

  it("renames a knowledge base and sets its description, warning that blocks name it", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Rename…" }));
    fireEvent.change(screen.getByLabelText("knowledge base name"), { target: { value: "HR Handbook" } });
    expect(screen.getByTestId("kb-rename-hint").textContent).toContain("Saved as hr-handbook");
    fireEvent.change(screen.getByLabelText("knowledge base description"), { target: { value: " Policies for staff " } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1", { method: "PATCH", json: { name: "hr-handbook", description: "Policies for staff" } });
    expect(screen.queryByLabelText("knowledge base name")).toBeNull(); // the form closes once saved
  });

  it("gives web pages time to be read, and clears a failed add once a later one succeeds", async () => {
    renderPage();
    fireEvent.click(await screen.findByText("Add documents")); // the form is folded once the base has documents
    apiFetch.mockImplementationOnce(async () => { throw new Error("the page could not be fetched"); });
    fireEvent.change(screen.getByLabelText("page address"), { target: { value: "https://example.org/a" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add page" })); });
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/documents/url",
      { method: "POST", json: { url: "https://example.org/a" }, timeoutMs: 600_000 });
    expect((await screen.findByRole("alert")).textContent).toContain("could not be fetched");
    fireEvent.change(screen.getByLabelText("text title"), { target: { value: "Note" } });
    fireEvent.change(screen.getByLabelText("text"), { target: { value: "Some text" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add text" })); });
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull()); // the old failure stayed on screen
  });

  const file = (name: string) => new File(["x"], name);

  it("says that none of several files went in when one cannot be read, and drops old refusals", async () => {
    renderPage();
    fireEvent.click(await screen.findByText("Add documents"));
    const input = screen.getByLabelText("upload files");
    apiFetch.mockImplementationOnce(async () => { throw new Error("'b.png' is a picture; reading it needs OCR"); });
    await act(async () => { fireEvent.change(input, { target: { files: [file("a.txt"), file("b.png"), file("c.exe")] } }); });
    const said = () => screen.queryAllByRole("alert").map((a) => a.textContent);
    await waitFor(() => expect(said()).toEqual([
      "'b.png' is a picture; reading it needs OCR. None of the 2 files were added: leave that one out and upload the others again.",
      "Not uploaded: c.exe: not a supported file type",
    ]));
    apiFetch.mockImplementationOnce(async () => { throw new Error("'b.png' is a picture"); });
    await act(async () => { fireEvent.change(input, { target: { files: [file("b.png")] } }); });
    await waitFor(() => expect(said()).toEqual(["'b.png' is a picture"])); // one file: nothing else was left out
    await act(async () => { fireEvent.change(input, { target: { files: [file("a.txt"), file("c.exe")] } }); });
    await waitFor(() => expect(said()).toEqual(["Not uploaded: c.exe: not a supported file type"])); // next to what went in
    fireEvent.change(screen.getByLabelText("text title"), { target: { value: "Note" } });
    fireEvent.change(screen.getByLabelText("text"), { target: { value: "Some text" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add text" })); });
    await waitFor(() => expect(said()).toEqual([]));
  });

  it("does not ask for what was in a knowledge base it has just deleted", async () => {
    let there = true;
    apiFetch.mockImplementation(async (path: string, init?: unknown) => {
      if ((init as { method?: string } | undefined)?.method === "DELETE") { there = false; return null as never; }
      if (path.endsWith("/knowledge")) return there ? [kb] : [];
      return path.endsWith("/documents") ? docs : [];
    });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Guide" })); // its chunks are open too
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/documents/d2/chunks"));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    apiFetch.mockClear();
    await act(async () => { fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" })); });
    expect(await screen.findByTestId("knowledge-empty")).toBeTruthy();
    expect(apiFetch.mock.calls.map(([path]) => path)).toEqual(["/knowledge/kb1", "/projects/prj_default/knowledge"]);
  });
});
