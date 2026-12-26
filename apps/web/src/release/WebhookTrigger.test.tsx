// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const PRESETS = [
  { id: "github", label: "GitHub", scheme: "hmac", secret: "generated", secret_label: "Secret", setup: "Settings › Webhooks.", docs: "", configurable: false },
  { id: "stripe", label: "Stripe", scheme: "hmac", secret: "vendor", secret_label: "Signing secret", setup: "Developers › Webhooks.", docs: "", configurable: false },
];
const STRIPE = { id: "tr_s", kind: "webhook", enabled: true, deployment_id: "d1", url: "/v1/hooks/tr_s", secret_set: false,
  config: { auth: "preset", preset: "stripe" }, warnings: [] };
const TOKEN = { id: "tr_t", kind: "webhook", enabled: true, deployment_id: "d1", url: null, secret_set: true,
  config: { auth: "token" }, warnings: [], sample_at: "2027-01-01T00:00:00Z" };
let made: Record<string, unknown> = {};

vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (path === "/webhook-presets") return PRESETS;
    if (path.endsWith("/deployments")) return [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    if (path === "/workflows/wf_1/triggers" && init?.method === "POST") return made;
    if (path.endsWith("/triggers")) return [STRIPE, TOKEN];
    if (path.endsWith("/sample")) return { listening_until: null, received_at: "2027-01-01T00:00:00Z", body: { user: { login: "octocat" } }, headers: {} };
    return {};
  }),
}));

const confirm = vi.hoisted(() => vi.fn(async () => true));
vi.mock("../ui/dialog", () => ({ confirmDialog: confirm, toast: vi.fn() }));

const { TriggersSection } = await import("./TriggersSection");
const { apiFetch } = await import("../api/client");

afterEach(() => { cleanup(); vi.mocked(apiFetch).mockClear(); });

const view = () => render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);

describe("Webhooks anyone can call (HELP-3)", () => {
  it("makes a secret address by default and shows it once, in full", async () => {
    made = { id: "tr_n", kind: "webhook", config: { auth: "token" }, url: null, secret: "hk_abc", secret_url: "/v1/hooks/tr_n/hk_abc" };
    view();
    fireEvent.click(screen.getByRole("button", { name: "+ Webhook" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/triggers", expect.objectContaining({
      method: "POST", json: expect.objectContaining({ kind: "webhook", config: { auth: "token" } }),
    })));
    expect((await screen.findByTestId("webhook-secret")).textContent).toContain(`${location.origin}/api/v1/hooks/tr_n/hk_abc`);
  });

  it("signs with an app's preset: shows how to set it up and sends the app's secret", async () => {
    made = { id: "tr_n", kind: "webhook", config: { auth: "preset", preset: "stripe" }, url: "/v1/hooks/tr_n", secret: null };
    view();
    fireEvent.change(screen.getByLabelText("how the sender proves it is them"), { target: { value: "preset" } });
    await screen.findByRole("option", { name: "Stripe" });
    fireEvent.change(screen.getByLabelText("app"), { target: { value: "stripe" } });
    expect(screen.getByTestId("preset-setup").textContent).toContain("Developers › Webhooks.");
    fireEvent.change(screen.getByLabelText("app secret"), { target: { value: "whsec_123456" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Webhook" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/triggers", expect.objectContaining({
      json: expect.objectContaining({ config: { auth: "preset", preset: "stripe" }, secret: "whsec_123456" }),
    })));
  });

  it("asks for the app's secret where it is still missing, and saves it", async () => {
    view();
    expect((await screen.findByTestId("webhook-needs-secret")).textContent).toContain("Refuses every call");
    fireEvent.change(screen.getByLabelText("Stripe secret"), { target: { value: "whsec_xyz789" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/tr_s", { method: "PATCH", json: { secret: "whsec_xyz789" } }));
  });

  it("shows a signed webhook's whole address, and offers no secret of its own where the app makes it", async () => {
    view();
    expect((await screen.findByTestId("webhook-address")).textContent).toBe(`${location.origin}/api/v1/hooks/tr_s`);
    await screen.findByText("Signed by Stripe");
    const [stripe, token] = screen.getAllByTestId("trigger-webhook").map((x) => x.textContent ?? "");
    expect(stripe).not.toContain("New secret");
    expect(token).toContain("New secret address");
  });

  it("asks before a new secret address: the one in use stops working", async () => {
    view();
    confirm.mockResolvedValueOnce(false);
    const button = await screen.findByRole("button", { name: "New secret address" });
    fireEvent.click(button);
    await waitFor(() => expect(confirm).toHaveBeenCalledWith(expect.objectContaining({ title: "Make a new secret address?", danger: true })));
    expect(vi.mocked(apiFetch).mock.calls.some(([, i]) => (i as { method?: string } | undefined)?.method === "PATCH")).toBe(false);
    fireEvent.click(button);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/tr_t", { method: "PATCH", json: { rotate_secret: true } }));
  });

  it("listens for a test delivery and maps a field from it", async () => {
    view();
    await screen.findAllByTestId("trigger-webhook");
    fireEvent.click(screen.getAllByRole("button", { name: "Listen for a test delivery" })[1]);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/tr_t/listen", { method: "POST", json: { on: true } }));
    fireEvent.click(screen.getAllByRole("button", { name: "Map fields" })[1]);
    fireEvent.change(await screen.findByLabelText("input field to fill"), { target: { value: "__other" } });
    fireEvent.change(screen.getByLabelText("field name"), { target: { value: "who" } });
    fireEvent.click(screen.getByTestId("pick-body.user.login"));
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/tr_t", {
      method: "PATCH", json: { input_mapping: { who: "{{ body.user.login }}" } },
    }));
  });
});
