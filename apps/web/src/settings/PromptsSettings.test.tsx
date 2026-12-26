// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, Link, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const builder = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ apiFetch }));
vi.mock("../api/session", () => ({ useCan: () => builder.is }));
const confirmDialog = vi.hoisted(() => vi.fn<(o: { title: string }) => Promise<boolean>>(async () => true));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog }));

const BASE = "/projects/prj_default/prompts";
const GREET = { name: "greet", description: "says hello", latest: 2, labels: { production: 1 }, updated_at: "" };
const VERSIONS = [
  { number: 2, text: "Hi {{ state.who }}", message: "shorter", labels: ["latest"], created_by: null, created_at: "2027-01-05T09:00:00Z" },
  { number: 1, text: "Hello {{ state.who }}", message: "", labels: ["production"], created_by: null, created_at: "2027-01-04T09:00:00Z" },
];
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
  if (init?.method) return { name: "greet", number: 3, text: "", labels: [], latest: 3 };
  if (path.startsWith(`${BASE}?`)) return { items: [GREET], next_cursor: null };
  if (path === `${BASE}/greet`) return { ...GREET, text: "Hi {{ state.who }}", created_at: "" };
  if (path.startsWith(`${BASE}/greet/versions`)) return { items: VERSIONS, next_cursor: null };
  if (path === `${BASE}/greet/usage`) {
    return { drafts: [{ workflow_id: "wf_1", workflow_name: "Support", blocks: [{ node_id: "n", block: "ask", field: "prompt", label: "production" }] }],
      deployments: [{ deployment_id: "dep_1", environment: "prod", workflow_id: "wf_1", workflow_name: "Support", semver: "1.0.0", versions: [1] }] };
  }
  if (path.startsWith(`${BASE}/greet/diff`)) return { a: 1, b: 2, lines: ["--- greet v1", "+++ greet v2", "@@ -1 +1 @@", "-Hello {{ state.who }}", "+Hi {{ state.who }}"] };
  return {};
});

const { PromptsSettings, lineKind } = await import("./PromptsSettings");

afterEach(() => { cleanup(); apiFetch.mockClear(); confirmDialog.mockClear(); builder.is = true; });

const renderIt = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <RouterProvider router={createMemoryRouter([{ path: "/", element: <><Link to="/away">away</Link><PromptsSettings /></> }, { path: "/away", element: <p>elsewhere</p> }])} />
  </QueryClientProvider>,
);

describe("Settings › Prompts", () => {
  it("lists the prompts with their newest version and labels, and opens one with its versions and where it is used", async () => {
    renderIt();
    expect(await screen.findByText("production → v1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "open greet" }));
    expect(((await screen.findByLabelText("greet text")) as HTMLTextAreaElement).value).toBe("Hi {{ state.who }}");
    expect(await screen.findByText(/published with version 1/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Support" }).getAttribute("href")).toBe("/workflows/wf_1");
    fireEvent.click(screen.getByRole("button", { name: "compare v1 and v2" }));
    expect((await screen.findByText("+Hi {{ state.who }}")).className).toBe("diff-add");
    expect(screen.getByText("-Hello {{ state.who }}").className).toBe("diff-del");
  });

  it("saves a new version and points a label at a version", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "open greet" }));
    fireEvent.change(await screen.findByLabelText("greet text"), { target: { value: "Hey {{ state.who }}" } });
    fireEvent.change(screen.getByLabelText("what changed"), { target: { value: "friendlier" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save version 3" })); });
    expect(apiFetch).toHaveBeenCalledWith(`${BASE}/greet/versions`, { method: "POST", json: { text: "Hey {{ state.who }}", message: "friendlier" } });
    fireEvent.change(screen.getByLabelText("label"), { target: { value: "staging" } });
    fireEvent.change(screen.getByLabelText("label version"), { target: { value: "2" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Point the label" })); });
    expect(apiFetch).toHaveBeenCalledWith(`${BASE}/greet/labels/staging`, { method: "PUT", json: { version: 2 } });
  });

  it("asks before text that is not saved is dropped: by Close, and by leaving the page", async () => {
    renderIt();
    const press = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
    fireEvent.click(await screen.findByRole("button", { name: "open greet" }));
    fireEvent.change(await screen.findByLabelText("greet text"), { target: { value: "Hey" } });
    confirmDialog.mockResolvedValueOnce(false);
    await press("open greet"); // Close
    expect(confirmDialog.mock.calls[0][0].title).toBe("Discard your changes to greet?");
    expect((screen.getByLabelText("greet text") as HTMLTextAreaElement).value).toBe("Hey");
    confirmDialog.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(screen.getByRole("link", { name: "away" })); });
    expect(screen.queryByText("elsewhere")).toBeNull();
    await press("open greet");
    expect(screen.queryByLabelText("greet text")).toBeNull();
    confirmDialog.mockClear();
    await act(async () => { fireEvent.click(screen.getByRole("link", { name: "away" })); }); // nothing typed: no question
    expect(await screen.findByText("elsewhere")).toBeTruthy();
    expect(confirmDialog).not.toHaveBeenCalled();
  });

  it("asks for nothing of a prompt just deleted", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "open greet" }));
    await screen.findByText(/published with version 1/);
    apiFetch.mockClear();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "delete greet" })); });
    expect(apiFetch.mock.calls.map(([path, init]) => [path, init?.method])).toEqual([[`${BASE}/greet`, "DELETE"], [`${BASE}?limit=500`, undefined]]);
  });

  it("a viewer reads the prompts and changes nothing", async () => {
    builder.is = false;
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "open greet" }));
    expect(((await screen.findByLabelText("greet text")) as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Save version/ })).toBeNull();
    expect(screen.queryByLabelText("prompt name")).toBeNull();
  });

  it("colours diff lines by kind", () => {
    expect(["+++ b", "--- a", "@@ -1 +1 @@", "+x", "-y", " z"].map(lineKind)).toEqual(["head", "head", "head", "add", "del", "same"]);
  });

  it("says why a label was not removed", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "open greet" }));
    const remove = await screen.findByRole("button", { name: "remove label production" });
    apiFetch.mockRejectedValueOnce(new Error("no longer there"));
    fireEvent.click(remove);
    expect((await screen.findByRole("alert")).textContent).toBe("Could not remove the label: no longer there");
  });
});
