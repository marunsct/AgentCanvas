// @vitest-environment jsdom
/** The knowledge page's reranker, document metadata and unanswered questions. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DocumentOut, KnowledgeBaseOut } from "../api/generated";

const QUESTIONS = [{ query: "Is there a pool?", count: 3, last_at: "2026-12-20T10:00:00Z", run_id: "run_1" }];
const apiFetch = vi.fn(async (path: string, _init?: unknown): Promise<unknown> => {
  if (path.endsWith("/chat-models")) return [{ id: "openai:gpt-x", label: "GPT X", provider: "OpenAI" }];
  if (path.endsWith("/secrets")) return [{ name: "COHERE_KEY" }];
  return path.includes("/unanswered?") ? QUESTIONS : {};
});
const confirm = vi.fn(async (_o: unknown) => true);
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../ui/dialog", () => ({ confirmDialog: confirm }));

const { DocumentMeta } = await import("./DocumentMeta");
const { formatMeta, parseMeta } = await import("./meta");
const { Reranker } = await import("./Reranker");
const { Unanswered } = await import("./Unanswered");

afterEach(() => { cleanup(); apiFetch.mockClear(); confirm.mockClear(); });

const show = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const press = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const doc = (meta: unknown) => ({ id: "d1", name: "Guide", meta }) as DocumentOut;
const kb = (rerank: unknown) => ({ id: "kb1", rerank }) as KnowledgeBaseOut;

describe("document metadata", () => {
  it("reads one field a line, and shows every value so that it is read back the same", () => {
    expect(parseMeta("team: sales\n\n year: 2026\nfinal: true\ntags: policy, travel\nurl: https://x.org/a:b")).toEqual({
      meta: { team: "sales", year: 2026, final: true, tags: ["policy", "travel"], url: "https://x.org/a:b" } });
    const odd = { a: "2026", b: "007", c: "x, y", d: ["one"], e: ["p, q", 2, false], "f: g": 'say "hi"', h: "true", i: "", j: "two\nlines", k: " pad " };
    expect(parseMeta(formatMeta(odd))).toEqual({ meta: odd });
    for (const [text, wrong] of [["team", 1], ["a: 1\n: b", 2], ["a:", 1], ["a: 1\na: 2", 2], ['a: "x" y', 1]] as const)
      expect(parseMeta(text)).toEqual({ wrong });
  });

  it("saves what was typed, clears it when empty, and names the line it cannot read", async () => {
    const changed = vi.fn();
    show(<DocumentMeta doc={doc({ team: "sales" })} base="/knowledge/kb1" builder onChange={changed} />);
    expect(screen.getByTestId("kb-meta").textContent).toContain("team: sales");
    await press("Edit metadata");
    fireEvent.change(screen.getByLabelText("Metadata", { selector: "textarea" }), { target: { value: "team: sales\nnonsense" } });
    await press("Save");
    expect(screen.getByRole("alert").textContent).toContain("Line 2");
    expect(apiFetch).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Metadata", { selector: "textarea" }), { target: { value: "" } });
    await press("Save");
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/documents/d1", { method: "PATCH", json: { meta: null } });
    expect(changed).toHaveBeenCalled();
  });

  it("offers no change to someone who may only read", () => {
    show(<DocumentMeta doc={doc({ team: "sales" })} base="/knowledge/kb1" builder={false} onChange={() => {}} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("reranker", () => {
  it("sets a service with its key as a project secret, or a model, and turns it off", async () => {
    show(<Reranker kb={kb(null)} base="/knowledge/kb1" builder onChange={() => {}} />);
    await press("Change reranker…");
    fireEvent.change(screen.getByLabelText("How to rerank"), { target: { value: "http" } });
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true); // no address yet
    fireEvent.change(screen.getByLabelText(/\/rerank endpoint/), { target: { value: "https://api.example.com/rerank " } });
    await screen.findByRole("option", { name: "COHERE_KEY" });
    fireEvent.change(screen.getByLabelText("Key from the project's secrets"), { target: { value: "COHERE_KEY" } });
    await press("Save");
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1", { method: "PATCH", json: {
      rerank: { kind: "http", url: "https://api.example.com/rerank", format: "cohere", api_key: { $secret: "COHERE_KEY" } } } });
    await press("Change reranker…");
    fireEvent.change(screen.getByLabelText("How to rerank"), { target: { value: "model" } });
    await screen.findByRole("option", { name: /GPT X/ });
    fireEvent.change(screen.getByLabelText("Model that reranks"), { target: { value: "openai:gpt-x" } });
    await press("Save");
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1", { method: "PATCH", json: { rerank: { kind: "model", model: "openai:gpt-x" } } });
    cleanup();
    show(<Reranker kb={kb({ kind: "model", model: "openai:gpt-x" })} base="/knowledge/kb1" builder onChange={() => {}} />);
    expect(screen.getByTestId("kb-rerank").textContent).toContain("by the model openai:gpt-x");
    await press("Change reranker…");
    fireEvent.change(screen.getByLabelText("How to rerank"), { target: { value: "" } });
    await press("Save");
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1", { method: "PATCH", json: { rerank: null } });
  });
});

describe("unanswered questions", () => {
  it("reads them when opened, for the period chosen, and clears them once confirmed", async () => {
    show(<Unanswered kbId="kb1" base="/knowledge/kb1" builder />);
    expect(apiFetch).not.toHaveBeenCalled();
    const box = screen.getByTestId("kb-unanswered") as HTMLDetailsElement;
    act(() => { box.open = true; fireEvent(box, new Event("toggle")); });
    expect((await screen.findByText("Is there a pool?")).closest("tr")!.textContent).toContain("3");
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "90" } });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/unanswered?days=90"));
    await screen.findByText("Is there a pool?");
    confirm.mockResolvedValueOnce(false);
    await press("Clear the list");
    expect(apiFetch).not.toHaveBeenCalledWith("/knowledge/kb1/unanswered", { method: "DELETE" });
    await press("Clear the list");
    expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/unanswered", { method: "DELETE" });
  });
});
