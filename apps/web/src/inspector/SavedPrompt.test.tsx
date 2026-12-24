// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { manifests, triage } from "../test/fixtures";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));

const BASE = "/projects/prj_default/prompts";
const GREET = { name: "greet", description: "says hello", latest: 2, labels: { production: 1 }, updated_at: "", created_at: "", text: "Hi {{ state.ticket }}" };
apiFetch.mockImplementation(async (path: string) => {
  if (path.startsWith(`${BASE}?`)) return { items: [GREET], next_cursor: null };
  if (path === `${BASE}/greet`) return GREET;
  if (path === `${BASE}/greet/versions/1`) return { number: 1, text: "Hello {{ state.ticket }}", message: "", labels: ["production"], created_at: "" };
  return new Promise(() => undefined);
});

const { useEditor } = await import("../editor/store");
const { ConfigForm } = await import("./ConfigForm");
const { linkOf, versionOf } = await import("./SavedPrompt");

afterEach(() => { cleanup(); apiFetch.mockClear(); });

function renderLlm(prompts?: Record<string, unknown>) {
  const wf = triage();
  const node = wf.nodes.find((n) => n.id === "n_cls")!;
  if (prompts) Object.assign(node, { prompts });
  const dispatch = vi.fn();
  useEditor.setState({ wf, dispatch });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ConfigForm element={node} manifest={manifests.get("core.llm")!} isResource={false} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return dispatch;
}

describe("a prompt setting linked to a saved prompt (AIQ-10)", () => {
  it("links a saved prompt: names it with the label latest and copies its text in as the fallback", async () => {
    const dispatch = renderLlm();
    expect(apiFetch).not.toHaveBeenCalled(); // no request until the person asks for the list
    fireEvent.click(screen.getByRole("button", { name: "Use a saved prompt…" }));
    const menu = await screen.findByLabelText("use a saved prompt for prompt");
    await screen.findByRole("option", { name: "greet · says hello" });
    dispatch.mockClear();
    await act(async () => { fireEvent.change(menu, { target: { value: "greet" } }); });
    expect(dispatch).toHaveBeenCalledWith([{
      op: "UpdateNode", id: "n_cls", patch: { prompts: { prompt: { name: "greet", label: "latest" } }, config: { prompt: "Hi {{ state.ticket }}" } },
    }]);
  });

  it("a linked setting shows the version its label points at, and can change the label or unlink", async () => {
    const dispatch = renderLlm({ prompt: { name: "greet", label: "production" } });
    expect(await screen.findByText("Test runs use version 1; publishing copies it into the workflow.")).toBeTruthy();
    expect((await screen.findByLabelText("the saved prompt's text")).textContent).toBe("Hello {{ state.ticket }}");
    dispatch.mockClear();
    fireEvent.change(screen.getByLabelText("prompt label"), { target: { value: "latest" } });
    expect(dispatch).toHaveBeenLastCalledWith([{ op: "UpdateNode", id: "n_cls", patch: { prompts: { prompt: { label: "latest" } } } }]);
    fireEvent.click(screen.getByRole("button", { name: "Unlink" }));
    expect(dispatch).toHaveBeenLastCalledWith([{ op: "UpdateNode", id: "n_cls", patch: { prompts: { prompt: null } } }]);
  });

  it("reads a block's link and the version a label points at", () => {
    expect(linkOf({ prompts: { prompt: { name: "greet" } } } as never, "prompt")).toEqual({ name: "greet" });
    expect(linkOf({} as never, "prompt")).toBeUndefined();
    expect(versionOf(GREET, "latest")).toBe(2);
    expect(versionOf(GREET, "production")).toBe(1);
    expect(versionOf(GREET, "staging")).toBeUndefined();
  });
});
