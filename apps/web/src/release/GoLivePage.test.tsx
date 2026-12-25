// @vitest-environment jsdom
/** The go-live page outside the editor: the drawer's own checklist and tabs, over the workflow it opened. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { triage } from "../test/fixtures";

const store = vi.hoisted(() => ({ load: vi.fn(), reset: vi.fn(), flush: vi.fn(async () => {}), dispatch: vi.fn(), select: vi.fn() }));
const state = vi.hoisted(() => ({ wf: null as unknown, unsaved: null as string | null, retrying: null }));
vi.mock("../editor/store", () => {
  const useEditor = (pick: (s: unknown) => unknown) => pick(state);
  useEditor.getState = () => ({ ...state, ...store });
  return { useEditor };
});
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1", ApiError: class extends Error {}, apiDownload: vi.fn(),
  apiFetch: vi.fn(async (path: string) => (path.endsWith("/go-live")
    ? { workflow_id: "wf_1", ready: false, done: 1, total: 2, checks: [
      { id: "tests", title: "It has a test", status: "todo", why: "None yet.", fix: { kind: "open", label: "Add one", to: "tests" } },
      { id: "trigger", title: "Something starts it", status: "todo", why: "Nothing does.", fix: { kind: "open", label: "Add a schedule", to: "publish:triggers" } },
    ] } : [])),
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("./PublishSection", () => ({ PublishSection: () => <p>publish section</p> }));
vi.mock("./TriggersSection", () => ({ TriggersSection: () => <p>triggers section</p> }));

const { GoLivePage } = await import("./GoLivePage");
const { useUi } = await import("../editor/ui");

const Where = () => { const l = useLocation(); return <p data-testid="where">{l.pathname}{l.search}</p>; };
function open(path = "/workflows/wf_1/go-live") {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path="/workflows/:id/go-live" element={<GoLivePage />} /><Route path="*" element={<Where />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  state.wf = { ...triage(), id: "wf_1", name: "Support inbox" };
  state.unsaved = null;
  store.load.mockReset();
  store.load.mockResolvedValue(undefined);
  store.reset.mockClear();
});
afterEach(() => { cleanup(); useUi.setState({ publish: null, side: null }); });

it("opens the workflow and shows its checklist and the Publish tabs", async () => {
  const { unmount } = open();
  expect(store.reset).toHaveBeenCalled(); // what another workflow still had to save is sent first
  expect(store.load).toHaveBeenCalledWith("wf_1");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Support inbox");
  expect(await screen.findByText("publish section")).toBeTruthy();
  fireEvent.click(await screen.findByTestId("go-live-fix-trigger")); // a fix on this page opens its tab here
  expect(await screen.findByText("triggers section")).toBeTruthy();
  unmount();
  expect(useUi.getState().publish).toBeNull(); // the editor does not open under its drawer
});

it("takes the reader to the tab a fix opens, also when it is the open one already", async () => {
  await new Promise((done) => requestAnimationFrame(done)); // the click of the test before this one
  const seen: string[] = [];
  const scroll = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = function (this: Element) { seen.push(this.id); };
  try {
    open("/workflows/wf_1/go-live?publish=triggers");
    fireEvent.click(await screen.findByTestId("go-live-fix-trigger"));
    await waitFor(() => expect(seen).toEqual(["publish-tab-triggers"]));
    expect(document.activeElement?.id).toBe("publish-tab-triggers");
  } finally { Element.prototype.scrollIntoView = scroll; }
});

it("leads into the editor only for what is done there", async () => {
  open();
  fireEvent.click(await screen.findByTestId("go-live-fix-tests"));
  expect((await screen.findByTestId("where")).textContent).toBe("/workflows/wf_1?side=tests");
});

it("opens the tab its address names, says why a workflow does not open, and what was not saved", async () => {
  open("/workflows/wf_1/go-live?publish=triggers");
  expect(await screen.findByText("triggers section")).toBeTruthy();
  cleanup();
  state.unsaved = "the server refused it";
  open();
  expect(screen.getAllByRole("alert").map((a) => a.textContent).join()).toContain("the server refused it");
  cleanup();
  store.load.mockRejectedValue(new Error("not found"));
  await act(async () => { open(); });
  expect(screen.getByRole("alert").textContent).toContain("not found");
});

it("does not show the workflow that was open before while this one loads", () => {
  state.wf = { ...triage(), id: "wf_other", name: "Another" };
  open();
  expect(screen.queryByText("Another")).toBeNull();
  expect(screen.getByRole("status")).toBeTruthy();
});
