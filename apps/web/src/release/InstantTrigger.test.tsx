// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const app = (id: string, title: string, trigger: string) => ({
  id, title, description: "", category: "", icon: "", docs: null, auth: "oauth2", actions: [], triggers: [{ name: trigger, title: "New item" }], knowledge: false,
  org: { enabled: true, params: {}, has_client: true }, connection: { service: null, you: null },
});
const usable = [
  { connector: "gmail", name: "Default", environments: null, is_default: true, status: "active" },
  { connector: "gmail", name: "Sales", environments: null, is_default: false, status: "active" },
];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string) => {
    if (path === "/connectors") return { enabled: true, connectors: [app("slack", "Slack", "new_message"), app("gmail", "Gmail", "new_email")] };
    if (path === "/webhook-push-triggers") return [{ connector: "slack", trigger: "new_message", preset: "slack", events: ["message.channels"] }];
    if (path === "/webhook-presets") return [{ id: "slack", label: "Slack", scheme: "hmac", secret: "vendor", secret_label: "Signing secret", setup: "Under Event Subscriptions.", docs: "https://docs.slack.dev" }];
    if (path.endsWith("/sample")) return { connector: "", trigger: "", title: "", description: "", input_schema: { type: "object", properties: {} }, sample: { text: "hi" } };
    if (path.endsWith("/connector-connections")) return usable;
    return {};
  }),
}));

const { NewAppTrigger } = await import("./AppTrigger");
const { InstantMark } = await import("./InstantTrigger");
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
afterEach(cleanup);

describe("instant app triggers (FIX-12)", () => {
  it("makes a webhook that stands for the app trigger, with the steps to set it up at the app", async () => {
    const onCreate = vi.fn(async () => true);
    wrap(<NewAppTrigger onCreate={onCreate} />);
    fireEvent.click(await screen.findByLabelText("Instant (webhook)"));
    const steps = screen.getByTestId("instant-steps").textContent ?? "";
    expect(steps).toContain("nothing is registered there for you");
    expect(steps).toContain("message.channels");
    expect(steps).toContain("Copy Slack's own secret (Signing secret)");
    expect(screen.queryByRole("note")).toBeNull(); // no service connection is needed
    fireEvent.click(screen.getByRole("button", { name: "+ App trigger" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith({
      auth: "preset", preset: "slack", source: { connector: "slack", trigger: "new_message", params: {} }, input_mapping: null,
    }, "webhook"));
  });

  it("only reads an app that cannot call, with the connection chosen by name", async () => {
    const onCreate = vi.fn(async () => true);
    wrap(<NewAppTrigger onCreate={onCreate} />);
    fireEvent.click(await screen.findByLabelText("Instant (webhook)"));
    fireEvent.change(screen.getByLabelText("app"), { target: { value: "gmail" } });
    expect(screen.queryByLabelText("Instant (webhook)")).toBeNull();
    fireEvent.change(await screen.findByLabelText("service connection"), { target: { value: "Sales" } });
    fireEvent.click(screen.getByRole("button", { name: "+ App trigger" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith({ connector: "gmail", trigger: "new_email", params: {}, input_mapping: null, connection: "Sales" }));
  });

  it("says on the trigger what it stands for", async () => {
    const t = { id: "tr", kind: "webhook", config: { source: { connector: "slack", trigger: "new_message", params: { channel: "C1" } } } } as never;
    wrap(<InstantMark trigger={t} app="Slack" event="New message" />);
    await waitFor(() => expect(screen.getByTestId("instant-mark").textContent).toBe(
      "Instant: New message in Slack · channel C1 Other calls are ignored. Events to send from Slack: message.channels."));
  });
});
