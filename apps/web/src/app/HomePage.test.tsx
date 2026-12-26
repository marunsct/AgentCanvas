// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const posts: { path: string; body: unknown }[] = [];
let setup: { done: boolean; default_model: { model: string } | null } = { done: true, default_model: { model: "ollama:qwen3" } };
let workflows: { id: string; name: string; version: number; updated_at: string }[] = [];
let copilotSettings: { enabled: boolean; resolved: { model: string; origin: string } | null } = { enabled: true, resolved: null };
let health: { status: string; detail: string; model?: string } | null = null;
let refused: string | null = null; // what the server answers a POST with instead
let opened: unknown = null; // the workflow GET /workflows/{id} answers with
let hang = true; // POSTs never answer: the round trip that used to leave the buttons enabled
const TEMPLATE = {
  id: "approval_workflow", name: "Approval workflow", description: "Drafts, then waits for a person.", node_count: 2,
  block_count: 3, category: "Getting started", tags: [], difficulty: "beginner", kit: [],
  steps: [{ name: "write draft", block: "Ask AI", pauses: false }, { name: "review", block: "Ask for approval", pauses: true }],
  needs: { models: ["anthropic:claude-sonnet-5-5"], tools: [], connectors: [], knowledge: [], approvals: 1, secrets: ["SLACK_TOKEN"] },
};
const DOCS = { ...TEMPLATE, id: "knowledge_qa", name: "Ask your documents", needs: { ...TEMPLATE.needs, knowledge: ["a knowledge base"], knowledge_bases: ["handbook"] } };
let bases: { id: string; name: string }[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") {
      posts.push({ path, body: init.json });
      if (refused) throw new Error(refused);
      return hang ? new Promise(() => undefined) : { id: "wf_new" };
    }
    if (path.startsWith("/workflows/")) return { ir: opened };
    if (path.includes("/copilot-settings")) return copilotSettings;
    if (path.includes("/model-health")) return health ?? { status: "ready", detail: "ok", model: "ollama:qwen3" };
    if (path.includes("/workflows")) return { items: workflows };
    if (path.includes("/setup")) return setup;
    if (path === "/templates") return [TEMPLATE, DOCS];
    if (path.endsWith("/knowledge")) return bases;
    return [];
  }),
}));
vi.mock("../release/Import", () => ({
  FORMAT_LABELS: {},
  FileImport: ({ onDone }: { onDone: (out: unknown) => void }) =>
    <button type="button" onClick={() => onDone({ id: "wf_i", name: "Brought in", report: ["check the prompt"] })}>import it</button>,
}));
const askFor = vi.fn();
vi.mock("../copilot/copilot", () => ({ useCopilot: { getState: () => ({ askFor }) } }));

const { HomePage, nameFrom } = await import("./HomePage");

beforeEach(() => {
  setup = { done: true, default_model: { model: "ollama:qwen3" } };
  workflows = [];
  hang = true;
  refused = null;
  copilotSettings = { enabled: true, resolved: null };
  health = null;
});
afterEach(() => { cleanup(); posts.length = 0; askFor.mockReset(); });

const Address = () => <p data-testid="address">{useLocation().search}</p>;
function renderHome(at = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[at]}><HomePage /><Address /></MemoryRouter></QueryClientProvider>);
}
// every query answers at once (the mock): a few turns of the event loop and the page has them all
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 2)); });

describe("HomePage (W-4)", () => {
  it("creates one workflow on a double-click of Create empty", async () => {
    renderHome();
    const button = screen.getByRole("button", { name: "Create empty" });
    await act(async () => { fireEvent.click(button); await new Promise((r) => setTimeout(r, 0)); });
    await act(async () => { fireEvent.click(button); }); // the second click of a double-click, a moment later
    expect(posts).toHaveLength(1);
  });

  it("says why a workflow could not be made where it was asked for, not below the templates", async () => {
    refused = "the name is too long";
    renderHome();
    await settle();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Create empty" })); });
    await settle();
    const why = screen.getByRole("alert");
    expect(why.textContent).toBe("the name is too long");
    expect(why.compareDocumentPosition(screen.getByTestId("template-gallery")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.click(screen.getByTestId("template-approval_workflow"));
    await act(async () => { fireEvent.click(screen.getByTestId("use-template")); });
    await settle();
    expect(screen.getByTestId("template-preview").textContent).toContain("the name is too long"); // the preview is what is on screen
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("opens a template's preview at its title: the button at its end takes the focus without scrolling to it", async () => {
    renderHome();
    await settle();
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    try {
      fireEvent.click(screen.getByTestId("template-approval_workflow"));
      expect(focus.mock.contexts).toEqual([screen.getByTestId("use-template")]);
      expect(focus.mock.calls).toEqual([[{ preventScroll: true }]]);
    } finally { focus.mockRestore(); }
  });

  it("says that a template's knowledge base is missing before its first run fails for it", async () => {
    renderHome();
    await settle();
    fireEvent.click(screen.getByTestId("template-knowledge_qa"));
    await settle();
    const note = screen.getByTestId("template-no-knowledge");
    expect(note.textContent).toContain("no knowledge base named “handbook” yet");
    expect(note.querySelector("a")?.getAttribute("href")).toBe("/knowledge");
    cleanup();
    bases = [{ id: "kb_1", name: "handbook" }];
    renderHome();
    await settle();
    fireEvent.click(screen.getByTestId("template-knowledge_qa"));
    await settle();
    expect(screen.queryByTestId("template-no-knowledge")).toBeNull();
    bases = [];
  });

  it("starts one guided build on a double-click", async () => {
    renderHome();
    await settle();
    const button = screen.getByTestId("start-tour");
    await act(async () => { fireEvent.click(button); await new Promise((r) => setTimeout(r, 0)); });
    await act(async () => { fireEvent.click(button); }); // the second click of a double-click, a moment later
    expect(posts).toHaveLength(1);
  });
});

describe("the list of workflows", () => {
  it("keeps its page, search and order in the address, so Back comes back to them", async () => {
    workflows = Array.from({ length: 30 }, (_, i) => ({ id: `wf_${i}`, name: `Flow ${String(i).padStart(2, "0")}`, version: 1, updated_at: "2026-12-01T00:00:00Z" }));
    renderHome();
    await settle();
    expect(screen.getByTestId("address").textContent).toBe(""); // as it opens: nothing to keep
    fireEvent.change(screen.getByLabelText("sort workflows"), { target: { value: "name" } });
    fireEvent.click(screen.getByLabelText("next page"));
    await settle();
    expect(screen.getByTestId("address").textContent).toBe("?sort=name&page=2");
    expect(screen.getByTestId("workflow-list").textContent).toContain("Flow 25");
    cleanup();
    renderHome("/?sort=name&page=2"); // Back from a workflow opened there
    await settle();
    expect(screen.getByTestId("workflow-list").textContent).toContain("Flow 29");
    expect(screen.getByTestId("workflow-list").textContent).not.toContain("Flow 00");
    expect(screen.getByTestId("address").textContent).toBe("?sort=name&page=2");
    fireEvent.change(screen.getByLabelText("search workflows"), { target: { value: "Flow 07" } });
    expect(screen.getByTestId("workflow-count").textContent).toBe("1 of 30 workflows");
    await waitFor(() => expect(screen.getByTestId("address").textContent).toBe("?q=Flow+07&sort=name"));
  });
});

describe("the guided build started again", () => {
  const flow = (id: string, a: string, b: string) => ({ id, kind: "flow", source: { node: a }, target: { node: b } });
  const DONE = { nodes: [{ id: "a", type: "core.llm", config: { prompt: "{{ state.tone }}" } }, { id: "r", type: "core.router" }, { id: "p", type: "core.approval" }],
    edges: [flow("1", "START", "r"), flow("2", "r", "a"), flow("3", "a", "p"), flow("4", "p", "END")], resources: [], state: { channels: [{ name: "tone" }] } };
  afterEach(() => { opened = null; localStorage.clear(); });

  it("carries on in a workflow that is not finished, and gets a fresh one when it is", async () => {
    hang = false;
    workflows = [{ id: "wf_old", name: "My first workflow", version: 1, updated_at: "2026-12-01T00:00:00Z" }];
    for (const [ir, made] of [[{ ...DONE, nodes: DONE.nodes.slice(0, 1) }, 0], [DONE, 1]] as const) {
      opened = ir;
      localStorage.clear();
      renderHome();
      await settle();
      await act(async () => { fireEvent.click(screen.getByTestId("start-tour")); });
      await settle();
      expect(posts).toHaveLength(made);
      expect(localStorage.getItem("agentcanvas.tour")).toBe(made ? "wf_new" : "wf_old");
      cleanup();
    }
  });
});

describe("HomePage first steps", () => {
  it("leads a new project with the build prompt and templates, an established one with its list", async () => {
    renderHome();
    await screen.findByLabelText("What do you want to build?"); // the lead prompt, once the list is known to be short
    const prompt = screen.getByTestId("build-prompt");
    const list = screen.getByRole("region", { name: "Workflows" });
    expect(prompt.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByTestId("template-gallery").compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    cleanup();

    // the first ones come first too: they were at the end of the page, below every template
    workflows = [{ id: "wf_a", name: "a", version: 1, updated_at: "2026-12-01T00:00:00Z" }];
    renderHome();
    await screen.findByLabelText("What do you want to build?");
    const [few, ...more] = screen.getAllByRole("region", { name: "Workflows" });
    expect(more).toHaveLength(0);
    expect(few.compareDocumentPosition(screen.getByTestId("build-prompt")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    cleanup();

    workflows = ["a", "b", "c"].map((n) => ({ id: `wf_${n}`, name: n, version: 1, updated_at: "2026-12-01T00:00:00Z" }));
    renderHome();
    await screen.findByText("Describe it, and the Copilot builds it");
    const later = screen.getByRole("region", { name: "Workflows" });
    expect(later.compareDocumentPosition(screen.getByTestId("build-prompt")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("sends a description to the Copilot in Build mode in a new workflow named after it", async () => {
    hang = false;
    renderHome();
    await settle();
    fireEvent.change(screen.getByLabelText("What do you want to build?"), { target: { value: "Sort support emails by topic.\nThen draft replies." } });
    await act(async () => { fireEvent.click(screen.getByTestId("build-prompt-go")); await new Promise((r) => setTimeout(r, 10)); });
    expect(posts).toEqual([{ path: "/projects/prj_default/workflows", body: { name: "Sort support emails by topic" } }]);
    expect(askFor).toHaveBeenCalledWith("Sort support emails by topic.\nThen draft replies.", "build");
  });

  it("brings an import's notes into view", async () => {
    const into = vi.fn();
    Element.prototype.scrollIntoView = into;
    try {
      renderHome();
      await settle();
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "import it" })); });
      expect(into.mock.contexts).toEqual([screen.getByTestId("import-notes")]);
    } finally {
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    }
  });

  it("brings the model notice into view: it opens below what is on screen, and the button looked dead", async () => {
    setup = { done: false, default_model: null };
    const into = vi.fn();
    Element.prototype.scrollIntoView = into;
    try {
      renderHome();
      await settle();
      expect(into).not.toHaveBeenCalled();
      await act(async () => { fireEvent.click(screen.getByTestId("start-tour")); });
      expect(into.mock.contexts).toEqual([screen.getByTestId("tour-model-gate")]);
    } finally {
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    }
  });

  it("asks to set up a model before the Copilot or the guided build, and goes ahead when told to", async () => {
    setup = { done: true, default_model: null }; // setup skipped
    renderHome();
    await settle();
    fireEvent.change(screen.getByLabelText("What do you want to build?"), { target: { value: "A FAQ bot" } });
    await act(async () => { fireEvent.click(screen.getByTestId("build-prompt-go")); });
    expect(screen.getByTestId("build-model-gate").textContent).toContain("Set up a model first");
    expect(posts).toHaveLength(0);
    await act(async () => { fireEvent.click(screen.getByTestId("start-tour")); });
    const gate = screen.getByTestId("tour-model-gate");
    expect(posts).toHaveLength(0);
    expect(gate.querySelector("a")?.getAttribute("href")).toBe("/settings/models");
    await act(async () => { fireEvent.click(gate.querySelector<HTMLButtonElement>("[data-testid=model-gate-anyway]")!); });
    expect(posts.map((p) => p.body)).toEqual([{ name: "My first workflow" }]);
  });

  it("offers no Continue anyway to the Copilot when it has no model at all, and points to its own", async () => {
    setup = { done: true, default_model: null };
    renderHome();
    await settle();
    fireEvent.change(screen.getByLabelText("What do you want to build?"), { target: { value: "A FAQ bot" } });
    await act(async () => { fireEvent.click(screen.getByTestId("build-prompt-go")); });
    const gate = screen.getByTestId("build-model-gate");
    expect(gate.querySelector("[data-testid=model-gate-anyway]")).toBeNull(); // it could only dead-end
    expect(screen.getByTestId("build-model-gate-copilot").querySelector("a")?.getAttribute("href")).toBe("/settings/copilot");
    fireEvent.click(screen.getByTestId("model-gate-cancel"));
    expect(screen.queryByTestId("build-model-gate")).toBeNull();
    cleanup();

    copilotSettings = { enabled: true, resolved: { model: "openai:gpt-5.2", origin: "Copilot settings" } }; // its own model
    renderHome();
    await settle();
    fireEvent.change(screen.getByLabelText("What do you want to build?"), { target: { value: "A FAQ bot" } });
    await act(async () => { fireEvent.click(screen.getByTestId("build-prompt-go")); });
    await act(async () => { fireEvent.click(screen.getByTestId("model-gate-anyway")); });
    expect(posts.map((p) => p.body)).toEqual([{ name: "A FAQ bot" }]);
  });

  it("gates on a model that does not answer, with the fix it needs", async () => {
    health = { status: "no_key", detail: "ANTHROPIC_API_KEY is not set: add it in Settings > Secrets", model: "anthropic:claude-haiku-5-5" };
    setup = { done: true, default_model: { model: "anthropic:claude-haiku-5-5" } };
    renderHome();
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("start-tour")); });
    const gate = screen.getByTestId("tour-model-gate");
    expect(posts).toHaveLength(0);
    expect(gate.textContent).toContain("Your model does not answer");
    expect(gate.textContent).toContain("ANTHROPIC_API_KEY is not set");
    expect(screen.getByTestId("model-gate-setup").getAttribute("href")).toBe("/settings/secrets");
  });

  it("leaves out the Copilot box when the Copilot is switched off", async () => {
    copilotSettings = { enabled: false, resolved: null };
    renderHome();
    await settle();
    expect(screen.queryByTestId("build-prompt")).toBeNull();
    expect(screen.getByRole("button", { name: "Create empty" })).toBeTruthy();
  });

  it("previews a template's steps and needs before creating it", async () => {
    renderHome();
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("template-approval_workflow")); });
    expect(posts).toHaveLength(0); // a click only opens the preview
    const preview = screen.getByTestId("template-preview");
    expect(screen.getByTestId("template-steps").textContent).toMatch(/write draft.*Ask AI.*review.*Ask for approval.*asks a person/);
    const needs = screen.getByTestId("template-needs").textContent;
    expect(needs).toContain("your project's model, ollama:qwen3 (in place of anthropic:claude-sonnet-5-5)");
    expect(needs).toContain("1 step wait");
    expect(needs).toContain("SLACK_TOKEN");
    await act(async () => { fireEvent.keyDown(preview, { key: "Escape" }); });
    expect(screen.queryByTestId("template-preview")).toBeNull();
    await act(async () => { fireEvent.click(screen.getByTestId("template-approval_workflow")); });
    await act(async () => { fireEvent.click(screen.getByTestId("use-template")); });
    expect(posts.map((p) => p.body)).toEqual([{ name: "Approval workflow", template: "approval_workflow" }]);
  });

  it("asks for a model in the preview when the project has none", async () => {
    const into = vi.fn();
    Element.prototype.scrollIntoView = into;
    setup = { done: true, default_model: null };
    renderHome();
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("template-approval_workflow")); });
    expect(screen.getByTestId("template-needs").textContent).toContain("a key for anthropic");
    expect(screen.queryByTestId("use-template")).toBeNull();
    expect(into).not.toHaveBeenCalled(); // the preview opened at the warning, its title out of sight
    await act(async () => { fireEvent.click(screen.getByTestId("model-gate-anyway")); });
    expect(posts).toHaveLength(1); // it only brought back "Use this template", to press once more
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });
});

describe("nameFrom", () => {
  it("names a workflow after the first line of its description, cut at a word", () => {
    expect(nameFrom("  Triage tickets!  \nmore")).toBe("Triage tickets");
    expect(nameFrom("")).toBe("Untitled workflow");
    const long = nameFrom("Read every support email that arrives, sort it by topic and urgency, and draft a reply for me");
    expect(long.length).toBeLessThanOrEqual(61);
    expect(long.endsWith("…")).toBe(true);
    expect(long).toBe("Read every support email that arrives, sort it by topic and…");
  });
});
