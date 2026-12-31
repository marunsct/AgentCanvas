// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: unknown };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { EventsPage } = await import("./EventsPage");
const { useMe } = await import("../api/session");

const as = (role: "builder" | "viewer") => useMe.setState((s) => ({ me: { ...s.me, role } }));
const event = (n: number, type = "crm.lead") => ({ id: `evt_${n}`, type, source: "api", status: "handled", created_at: "2026-01-01T00:00:00Z", data: { n } });
const handler = { import_path: "events.crm:on_lead", type: "crm.lead", name: "on_lead", filter: null, targets: ["Triage"] };
let log: (q: URLSearchParams) => unknown;
let send: (path: string, json: unknown) => unknown;

beforeEach(() => {
  as("builder");
  log = () => [];
  send = (_p, json) => ({ event_id: null, status: "dry run", type: (json as { type: string }).type, handlers: [] });
  apiFetch.mockImplementation(async (path, init) => {
    if (init?.method) return send(path, init.json);
    if (path.includes("/events?")) return log(new URLSearchParams(path.split("?")[1]));
    return { handlers: [handler], schemas: ["crm.deal"], problems: [] };
  });
});
afterEach(() => { cleanup(); apiFetch.mockReset(); useMe.setState((s) => ({ me: { ...s.me, role: "admin" } })); });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><EventsPage /></MemoryRouter></QueryClientProvider>);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const fill = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const posts = () => apiFetch.mock.calls.filter(([, i]) => i?.method).map(([p, i]) => [p.replace(/^\/projects\/[^/]+/, ""), i!.json]);

describe("Events", () => {
  it("tries an event without starting anything, then sends it, and shows what each handler did", async () => {
    show();
    await screen.findByText("on_lead");
    expect(button("Send").disabled).toBe(true); // no type yet
    fill("event type", "crm.lead");
    await act(async () => fireEvent.click(button("Dry run")));
    expect((await screen.findByTestId("event-result")).textContent).toContain("No handler subscribes to crm.lead");
    send = (_p, json) => ({ event_id: "evt_9", status: "handled", type: (json as { type: string }).type, handlers: [
      { handler: "on_lead", actions: [{ start: "Triage" }], skipped: null, error: null, runs: ["run_1"] },
      { handler: "other", actions: [], skipped: "the filter", error: null, runs: [] }, { handler: "bad", actions: [], skipped: null, error: "KeyError", runs: [] }] });
    await act(async () => fireEvent.click(button("Send")));
    await waitFor(() => expect(screen.getByTestId("event-result").textContent).toMatch(/started run_1.*skipped \(the filter\).*KeyError/));
    expect(posts()).toEqual([["/events/dry-run", { type: "crm.lead", data: {} }], ["/events", { type: "crm.lead", data: {} }]]);
  });

  it.each(["{", "null", "5", "[1]", '"text"'])("does not send %s: an event's data is an object", async (data) => {
    show();
    fill("event type", "crm.lead");
    fill("event data", data);
    expect([button("Send").disabled, button("Dry run").disabled]).toEqual([true, true]);
  });

  it("filters the log and loads older events from where the page ended", async () => {
    log = (q) => (q.get("before") ? [event(51, "crm.old")] : Array.from({ length: 50 }, (_, i) => event(i + 1)));
    show();
    await act(async () => fireEvent.click(await screen.findByRole("button", { name: "Load older" })));
    await screen.findByRole("option", { name: "crm.old" });
    expect(screen.queryByRole("button", { name: "Load older" })).toBeNull(); // a short page is the last
    expect(apiFetch.mock.calls.some(([p]) => p.includes("before=evt_50"))).toBe(true);
    log = (q) => (q.get("type") === "crm.deal" ? [] : [event(1)]);
    fill("filter events by type", "crm.deal");
    expect(await screen.findByText("No crm.deal events.")).toBeTruthy();
  });

  it("puts a logged event in the form to send it again", async () => {
    log = () => [event(7)];
    show();
    fireEvent.click(await screen.findByRole("button", { name: "replay" }));
    expect((screen.getByLabelText("event type") as HTMLInputElement).value).toBe("crm.lead");
    expect(JSON.parse((screen.getByLabelText("event data") as HTMLTextAreaElement).value)).toEqual({ n: 7 });
  });

  it("shows a viewer the map and the log, and no way to send", async () => {
    as("viewer");
    log = () => [event(7)];
    show();
    await screen.findByText("handled");
    expect(screen.queryByLabelText("event type")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
