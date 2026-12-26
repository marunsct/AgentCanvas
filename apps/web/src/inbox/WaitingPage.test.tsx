// @vitest-environment jsdom
/** P4: what waits for someone who only runs apps, decided without the Inbox, a run or a workflow in sight. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import { setLocale } from "../i18n";
import { WaitingPage } from "./WaitingPage";

vi.mock("../api/client", () => ({
  ApiError: class extends Error {}, apiFetch: vi.fn() }));
const api = vi.mocked(apiFetch);
const item = (id: string, over = {}) => ({
  id, kind: "approval", title: "Refunds", step: "Approve refund", payload: { value: `refund ${id}` },
  created_at: new Date().toISOString(), preview: false, ...over,
});
let waits: ReturnType<typeof item>[];

beforeEach(() => {
  waits = [item("a"), item("b", { step: null })];
  api.mockReset();
  api.mockImplementation(async (path: string) => (path === "/waiting" ? { items: waits, next_cursor: null } : { decided: true }) as never);
});
afterEach(async () => { cleanup(); await setLocale("en"); });

function open(path = "/waiting") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}><WaitingPage /></MemoryRouter></QueryClientProvider>);
}

it("lists what names the person, with no link into the workspace, and decides one", async () => {
  open();
  const [first, second] = await screen.findAllByTestId("waiting-item");
  expect(first.textContent).toContain("Refunds");
  expect(first.textContent).toContain("refund a");
  expect(within(second).queryAllByRole("link")).toEqual([]);
  expect(screen.queryAllByRole("link")).toEqual([]);
  fireEvent.click(within(first).getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(screen.getAllByTestId("waiting-item")).toHaveLength(1));
  expect(api).toHaveBeenCalledWith("/waiting/a/decision", { method: "POST", json: { value: { approved: true } } });
  expect(api.mock.calls.every(([path]) => String(path).startsWith("/waiting"))).toBe(true); // nothing they may not read
});

it("lists every page of what waits, not the first hundred", async () => {
  api.mockImplementation(async (path: string) => (path === "/waiting"
    ? { items: [item("a")], next_cursor: "a" } : { items: path === "/waiting?cursor=a" ? [item("b")] : [], next_cursor: null }) as never);
  open();
  await waitFor(() => expect(screen.getAllByTestId("waiting-item").map((x) => x.id)).toEqual(["waiting-a", "waiting-b"]));
});

it("keeps an item whose decision failed, and says why under it", async () => {
  api.mockImplementation(async (path: string) => {
    if (path === "/waiting") return { items: waits, next_cursor: null } as never;
    throw new Error("the server is restarting");
  });
  open();
  const [first, second] = await screen.findAllByTestId("waiting-item");
  fireEvent.click(within(first).getByRole("button", { name: "Reject" }));
  expect((await within(first).findByRole("alert")).textContent).toContain("the server is restarting");
  expect(within(second).queryByRole("alert")).toBeNull();
});

it("shows the item a notice links to, or says that it no longer waits for them", async () => {
  open("/waiting?item=b");
  await waitFor(() => expect(screen.getAllByTestId("waiting-item")[1].getAttribute("aria-current")).toBe("true"));
  expect(screen.queryByTestId("waiting-gone")).toBeNull();
  cleanup();
  open("/waiting?item=zz");
  expect(await screen.findByTestId("waiting-gone")).toBeTruthy();
});

it("says so when nothing waits, in the reader's language", async () => {
  waits = [];
  await setLocale("de");
  open();
  expect((await screen.findByTestId("waiting-empty")).textContent).toContain("Ihre Entscheidung");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Wartet auf mich");
});
