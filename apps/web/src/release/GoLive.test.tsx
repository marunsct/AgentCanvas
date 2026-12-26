// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
const editor = vi.hoisted(() => ({ dispatch: vi.fn(), flush: vi.fn(async () => {}), select: vi.fn() }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ useCan: () => true }));
vi.mock("../editor/store", () => {
  const useEditor = (pick: (s: unknown) => unknown) => pick({ wf: { id: "wf_1" } });
  useEditor.getState = () => editor;
  return { useEditor };
});

const EDIT = { op: "UpdateSettings", patch: { budget: { daily_max_cost_usd: 10 } } };
const checks = (trigger: "todo" | "ok") => ({
  workflow_id: "wf_1", ready: false, done: trigger === "ok" ? 3 : 2, total: 5,
  checks: [
    { id: "model", title: "The AI model answers", status: "ok", why: "claude-haiku-5-5 answered." },
    { id: "sample_run", title: "A sample run worked", status: "todo", why: "Nothing has run yet.", fix: { kind: "open", label: "Run the sample", to: "run" } },
    { id: "spend_cap", title: "A spending limit", status: "warn", why: "Nothing stops a runaway loop.", fix: { kind: "edit", label: "Limit it to 10 USD a day", edit: EDIT } },
    { id: "published", title: "Published", status: "todo", why: "Not published yet.", fix: { kind: "open", label: "Publish it", to: "publish:api" } },
    { id: "trigger", title: "Something starts it", status: trigger, why: trigger === "ok" ? "The form is on." : "The form is off.",
      fix: { kind: "action", label: "Turn the form on" } },
  ],
});
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
  if (path.endsWith("/go-live/trigger/fix") && init?.method === "POST") return checks("ok");
  if (path.endsWith("/go-live")) return checks("todo");
  return {};
});

const { GoLive, openTarget } = await import("./GoLive");
const { useUi } = await import("../editor/ui");
const { panelId } = await import("../editor/Tabs");

afterEach(() => { cleanup(); apiFetch.mockClear(); editor.dispatch.mockClear(); useUi.setState({ publish: null, side: null }); });

function renderIt() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><Routes><Route path="*" element={<GoLive wfId="wf_1" />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the Go-live checklist (HELP-8)", () => {
  it("leads into the editor for what is done there, on a page of its own", () => {
    const go = vi.fn();
    openTarget("run", go, "/workflows/wf_1");
    openTarget("tests", go, "/workflows/wf_1");
    openTarget("node:n_send", go, "/workflows/wf_1");
    openTarget("/settings/models", go, "/workflows/wf_1");
    expect(go.mock.calls.map(([to]) => to)).toEqual([
      "/workflows/wf_1?side=run", "/workflows/wf_1?side=tests", "/workflows/wf_1?node=n_send", "/settings/models"]);
    openTarget("publish:triggers", go, "/workflows/wf_1"); // on the page itself
    expect(useUi.getState().publish).toBe("triggers");
    expect(go).toHaveBeenCalledTimes(4);
  });

  it("says what is left, why, and offers one fix for each", async () => {
    renderIt();
    expect((await screen.findByTestId("go-live-left")).textContent).toContain("2 of 5 done");
    expect(screen.getByTestId("go-live-model").textContent).toContain("answered");
    expect(screen.queryByTestId("go-live-fix-model")).toBeNull(); // done: nothing to do
    expect(screen.getByTestId("go-live-fix-trigger").textContent).toBe("Turn the form on");
  });

  it("has one main button, on the first thing left to do", async () => {
    renderIt();
    const first = await screen.findByTestId("go-live-fix-sample_run");
    expect([...document.querySelectorAll("button.primary")]).toEqual([first]);
  });

  it("stays open and says how many warnings stand when nothing is to do (P3)", async () => {
    const list = checks("ok");
    list.ready = true;
    list.checks = list.checks.filter((c) => c.status !== "todo");
    list.checks.push({ id: "alerts", title: "Someone hears", status: "warn", why: "Nobody is told." } as never);
    apiFetch.mockResolvedValueOnce(list);
    renderIt();
    expect((await screen.findByTestId("go-live-look")).textContent).toBe("Ready, 2 to look at");
    expect((screen.getByTestId("go-live") as HTMLDetailsElement).open).toBe(true);
    expect(screen.queryByTestId("go-live-ready")).toBeNull();
  });

  it("folds to Ready only when nothing is left at all", async () => {
    const list = checks("ok");
    list.ready = true;
    list.checks = list.checks.filter((c) => c.status === "ok");
    apiFetch.mockResolvedValueOnce(list);
    renderIt();
    expect((await screen.findByTestId("go-live-ready")).textContent).toContain("Ready: it does its job on its own");
    expect((screen.getByTestId("go-live") as HTMLDetailsElement).open).toBe(false);
  });

  it("does an action fix on the server and shows the new list", async () => {
    renderIt();
    await act(async () => { fireEvent.click(await screen.findByTestId("go-live-fix-trigger")); });
    expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/go-live/trigger/fix", { method: "POST" });
    expect((await screen.findByTestId("go-live-left")).textContent).toContain("3 of 5 done");
  });

  it("applies a fix of several steps as one change", async () => {
    const commands = [{ op: "UpdateNode", id: "n_1", patch: {} }, { op: "UpdateResource", id: "r_1", patch: {} }];
    const list = checks("todo");
    list.checks[2] = { ...list.checks[2], id: "apps", fix: { kind: "edit", label: "Let them choose", edit: { commands } } } as never;
    apiFetch.mockResolvedValueOnce(list);
    renderIt();
    await act(async () => { fireEvent.click(await screen.findByTestId("go-live-fix-apps")); });
    expect(editor.dispatch).toHaveBeenCalledWith(commands);
  });

  it("makes the spending limit an editor change that undo takes back", async () => {
    renderIt();
    await act(async () => { fireEvent.click(await screen.findByTestId("go-live-fix-spend_cap")); });
    expect(editor.dispatch).toHaveBeenCalledWith([EDIT]);
    expect(editor.flush).toHaveBeenCalled();
  });

  it("opens where the rest is done: a Publish tab or the Run panel", async () => {
    renderIt();
    fireEvent.click(await screen.findByTestId("go-live-fix-published"));
    expect(useUi.getState().publish).toBe("api");
    fireEvent.click(screen.getByTestId("go-live-fix-sample_run"));
    expect(useUi.getState().side?.tab).toBe("run");
    expect(useUi.getState().publish).toBeNull(); // the drawer closes over the panel it opens
  });
});

it("opens the section a fix is about, once it is drawn: the button led to four closed lines", async () => {
  const panel = document.body.appendChild(document.createElement("div"));
  panel.id = panelId("publish", "share");
  try {
    openTarget("publish:share:website", () => {});
    expect(useUi.getState().publish).toBe("share");
    panel.innerHTML = `<details data-section="app"><summary>App</summary></details><details data-section="website"><summary>Share</summary></details>`;
    await waitFor(() => expect(panel.querySelector<HTMLDetailsElement>("[data-section=website]")!.open).toBe(true));
    expect(panel.querySelector<HTMLDetailsElement>("[data-section=app]")!.open).toBe(false);
  } finally { panel.remove(); }
});
