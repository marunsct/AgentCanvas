// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const builder = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ useCan: () => builder.is }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));

const KEPT = { id: "acn_1", name: "Tickets", kind: "http_auth", kind_label: "Web API sign-in", steps: ["action.http"],
  config: { scheme: "bearer", hosts: ["api.example.com"] }, secrets_set: ["token"], needs: null, status: "failed",
  status_detail: "the test address answered HTTP 401", created_at: "", updated_at: "" };
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) =>
  init?.method === "POST" && path.endsWith("/test") ? { ok: true, error: null } : init?.method ? KEPT : [KEPT]);

const { ActionConnections, toBody, EMPTY, kindDefaults, withSecurity } = await import("./ActionConnections");

afterEach(() => { cleanup(); apiFetch.mockClear(); builder.is = true; });

const renderIt = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ActionConnections /></MemoryRouter></QueryClientProvider>);

describe("Settings › Mailboxes and webhooks", () => {
  it("adds a mail server with its password, sent once and never shown", async () => {
    renderIt();
    await screen.findByText("Tickets");
    fireEvent.click(screen.getByRole("button", { name: "Add a connection" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Support mailbox" } });
    fireEvent.change(screen.getByLabelText("Mail server"), { target: { value: "smtp.example.com" } });
    fireEvent.change(screen.getByLabelText("User name"), { target: { value: "support" } });
    fireEvent.change(screen.getByLabelText("Send as"), { target: { value: "support@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw" } });
    expect((screen.getByLabelText("Password") as HTMLInputElement).type).toBe("password");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add connection" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/action-connections", { method: "POST", json: {
      name: "Support mailbox", kind: "smtp", secret: { password: "pw" },
      config: { host: "smtp.example.com", port: 587, security: "starttls", username: "support", from: "support@example.com" } } });
  });

  it("says how the last test went, tests again, and keeps the key when it is not typed again", async () => {
    renderIt();
    expect(await screen.findByText("Last test failed: the test address answered HTTP 401")).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByLabelText("test Tickets")); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/action-connections/acn_1/test", { method: "POST" });
    fireEvent.click(screen.getByLabelText("edit Tickets"));
    expect((screen.getByLabelText("Only for these hosts") as HTMLInputElement).value).toBe("api.example.com");
    expect(screen.getByLabelText("Token (leave empty to keep it)")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Only for these hosts"), { target: { value: "api.example.com, eu.example.com" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/action-connections/acn_1", { method: "PATCH", json: {
      name: "Tickets", config: { scheme: "bearer", hosts: ["api.example.com", "eu.example.com"] } } });
  });

  it("forgets a refusal when the form is closed, and when something else works", async () => {
    const answer = apiFetch.getMockImplementation()!;
    const refuse = async (path: string, init?: { method?: string }) => {
      if (init?.method === "POST" && !path.endsWith("/test")) throw new Error("the name is taken");
      return answer(path, init);
    };
    try {
      apiFetch.mockImplementation(refuse);
      renderIt();
      fireEvent.click(await screen.findByRole("button", { name: "Add a connection" }));
      fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Tickets" } });
      fireEvent.click(screen.getByRole("button", { name: "Add connection" }));
      expect((await screen.findByRole("alert")).textContent).toContain("the name is taken");
      fireEvent.click(screen.getByRole("button", { name: "test Tickets" }));
      await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
      fireEvent.click(screen.getByRole("button", { name: "Add connection" }));
      await screen.findByRole("alert");
      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    } finally { apiFetch.mockImplementation(answer); }
  });

  it("deletes after asking", async () => {
    renderIt();
    await act(async () => { fireEvent.click(await screen.findByLabelText("delete Tickets")); });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/action-connections/acn_1", { method: "DELETE" }));
  });

  it("is read-only for a viewer", async () => {
    builder.is = false;
    renderIt();
    await screen.findByText("Tickets");
    expect(screen.queryByRole("button", { name: "Add a connection" })).toBeNull();
    expect(screen.queryByLabelText("test Tickets")).toBeNull();
  });

  it("adds a Slack webhook: its address is a secret, typed like a password and never shown", async () => {
    renderIt();
    await screen.findByText("Tickets");
    fireEvent.click(screen.getByRole("button", { name: "Add a connection" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Support channel" } });
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "slack_webhook" } });
    expect(screen.getByText(/Incoming Webhooks/)).toBeTruthy();
    expect((screen.getByLabelText("Address") as HTMLInputElement).type).toBe("password");
    fireEvent.change(screen.getByLabelText("Address"), { target: { value: "https://hooks.slack.com/services/T/B/x" } });
    fireEvent.change(screen.getByLabelText("Channel (shown only)"), { target: { value: "#support" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add connection" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/action-connections", { method: "POST", json: {
      name: "Support channel", kind: "slack_webhook", config: { channel: "#support" }, secret: { url: "https://hooks.slack.com/services/T/B/x" } } });
  });

  it("sends a bot's token, a webhook's token and whether it may reach the company network", () => {
    expect(toBody({ ...EMPTY, name: "Bot", kind: "slack_bot", channel: " #general ", secret: "xoxb-1", url: "ignored" }))
      .toEqual({ name: "Bot", kind: "slack_bot", config: { channel: "#general" }, secret: { token: "xoxb-1" } });
    expect(toBody({ ...EMPTY, name: "Zap", kind: "webhook", url: "https://hooks.zapier.com/x", secret: "t", privateNetwork: true, channel: "x" }))
      .toEqual({ name: "Zap", kind: "webhook", config: { allow_private_network: true }, secret: { url: "https://hooks.zapier.com/x", token: "t" } });
    expect(toBody({ ...EMPTY, name: "Teams", kind: "teams_webhook" })).toEqual({ name: "Teams", kind: "teams_webhook", config: {} });
  });

  it("sends only the settings of the sign-in chosen", () => {
    expect(toBody({ ...EMPTY, name: "K", kind: "http_auth", scheme: "api_key", header: "X-Key", hosts: "A.example.com", username: "u", secret: "k" }))
      .toEqual({ name: "K", kind: "http_auth", config: { scheme: "api_key", header: "X-Key", hosts: ["a.example.com"] }, secret: { token: "k" } });
    expect(toBody({ ...EMPTY, name: "B", kind: "http_auth", scheme: "basic", hosts: "h.example.com", username: "u", secret: "p" }).secret).toEqual({ password: "p" });
  });

  it("picks the usual port with the encryption, and leaves another one alone", () => {
    const smtp = { ...EMPTY, ...kindDefaults("smtp") };
    expect(withSecurity(smtp, "tls")).toEqual({ security: "tls", port: "465" });
    expect(withSecurity({ ...smtp, port: "2525" }, "tls")).toEqual({ security: "tls" });
    expect(withSecurity({ ...EMPTY, ...kindDefaults("imap") }, "starttls")).toEqual({ security: "starttls", port: "143" });
  });

  it("a connection can be one environment's only", () => {
    expect(toBody({ ...EMPTY, name: "Alerts", kind: "webhook", url: "https://hooks.example.com/x", environment: "prod" }))
      .toMatchObject({ name: "Alerts", kind: "webhook", environment: "prod" });
    expect(toBody({ ...EMPTY, name: "Alerts", kind: "webhook" })).not.toHaveProperty("environment");
  });
});

describe("a mailbox connection (HELP-4)", () => {
  it("reads over TLS on 993 by default and sends its address", () => {
    const d = { ...EMPTY, ...kindDefaults("imap"), name: "Inbox", host: " imap.example.com ", username: "me", from: "help@example.com", secret: "pw" };
    expect(toBody(d)).toEqual({ name: "Inbox", kind: "imap", config: { host: "imap.example.com", port: 993, security: "tls",
      username: "me", address: "help@example.com" }, secret: { password: "pw" } });
    expect(kindDefaults("smtp")).toEqual({ kind: "smtp", port: "587", security: "starttls" });
  });
});
