// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
const confirmDialog = vi.hoisted(() => vi.fn<(o: { title: string }) => Promise<boolean>>(async () => true));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog }));

const HOOK = { id: "ewh_1", url: "https://example.com/events", types: ["run.failed"], project_id: null, active: true, description: "",
  created_at: "2027-01-15T08:00:00Z", updated_at: "2027-01-15T08:00:00Z" };
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
  if (path === "/org/webhook-event-types") return [{ type: "run.failed", description: "A run ended with an error." },
    { type: "deployment.published", description: "A version was published to an environment." }];
  if (path === "/org/webhooks" && init?.method === "POST") return { ...HOOK, ...init.json, id: "ewh_2", secret: "whsec_once" };
  if (path === "/org/webhooks") return [HOOK];
  if (path.endsWith("/deliveries")) return [{ id: "dlv_1", event_id: "evt_1", type: "run.failed", status: "failed", attempts: 8,
    last_status: 503, last_error: "answered 503", created_at: "2027-01-15T08:00:00Z", delivered_at: null, next_at: null, payload: {} }];
  if (path.endsWith("/redeliver")) return { id: "dlv_2", status: "delivered" };
  return {};
});

const { OrgWebhooks } = await import("./OrgWebhooks");

afterEach(() => { cleanup(); apiFetch.mockClear(); confirmDialog.mockClear(); });

describe("Settings › Organisation › Event webhooks (DEV-4)", () => {
  it("adds an address with the events picked and shows its secret once", async () => {
    render(<QueryClientProvider client={new QueryClient()}><OrgWebhooks /></QueryClientProvider>);
    fireEvent.change(await screen.findByLabelText("webhook address"), { target: { value: "https://example.com/new" } });
    fireEvent.click(await screen.findByText("deployment.published"));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/webhooks", {
      method: "POST", json: { url: "https://example.com/new", types: ["run.failed", "deployment.published"] },
    });
    expect((await screen.findByTestId("org-webhook-secret")).textContent).toBe("whsec_once");
  });

  it("asks before a new secret stops the old one, and before an address is added twice", async () => {
    render(<QueryClientProvider client={new QueryClient()}><OrgWebhooks /></QueryClientProvider>);
    confirmDialog.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "New secret" })); });
    expect(confirmDialog.mock.calls[0][0].title).toBe("Make a new signing secret?");
    expect(apiFetch.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "New secret" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/webhooks/ewh_1", { method: "PATCH", json: { new_secret: true } });

    fireEvent.change(screen.getByLabelText("webhook address"), { target: { value: "https://example.com/events/" } });
    confirmDialog.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add" })); });
    expect(confirmDialog.mock.calls.at(-1)![0].title).toBe("Add this address again?");
    expect(apiFetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("shows each delivery and sends one again", async () => {
    render(<QueryClientProvider client={new QueryClient()}><OrgWebhooks /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Deliveries" }));
    expect((await screen.findByRole("table", { name: "deliveries" })).textContent).toContain("answered 503");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send again" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/webhooks/ewh_1/deliveries/dlv_1/redeliver", { method: "POST" });
  });

  it("says why an address was not deleted, and why a delivery could not be tried", async () => {
    const usual = apiFetch.getMockImplementation()!;
    apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
      if (init?.method === "DELETE") throw new Error("The server cannot be reached");
      if (path.endsWith("/test")) throw new Error("this webhook is switched off");
      return usual(path, init);
    });
    try {
      render(<QueryClientProvider client={new QueryClient()}><OrgWebhooks /></QueryClientProvider>);
      fireEvent.click(await screen.findByRole("button", { name: "Deliveries" }));
      fireEvent.click(await screen.findByRole("button", { name: "Send test" }));
      expect((await screen.findByRole("alert")).textContent).toBe("this webhook is switched off");
      fireEvent.click(screen.getByRole("button", { name: "Hide deliveries" }));
      fireEvent.click(screen.getByRole("button", { name: `delete webhook ${HOOK.url}` }));
      expect((await screen.findByRole("alert")).textContent).toBe("The server cannot be reached"); // it stayed listed, and nothing was said
    } finally { apiFetch.mockImplementation(usual); }
  });
});
