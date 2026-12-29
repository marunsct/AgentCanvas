// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));

const stored = { email: { enabled: false, to: [], available: true }, slack: false, webhook_url: null, webhook_secret_set: false };
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
  if (path === "/org/notifications/test") return [{ channel: "slack", ok: false, error: "hooks.slack.com answered HTTP 404" }];
  if (init?.method === "PUT") {
    const j = init.json ?? {};
    return { ...stored, slack: Boolean(j.slack_url), webhook_url: j.webhook_url ?? null, webhook_secret_set: Boolean(j.webhook_url),
      webhook_secret: j.webhook_url ? "whsec_shown_once" : null };
  }
  return stored;
});

const { NotificationSettings } = await import("./NotificationSettings");

afterEach(() => { cleanup(); apiFetch.mockClear(); });

function renderIt() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NotificationSettings /></QueryClientProvider>);
}

describe("Settings › Organisation › Notifications", () => {
  it("sends only what changed and shows the webhook's secret once", async () => {
    renderIt();
    fireEvent.change(await screen.findByLabelText("Slack webhook address"), { target: { value: "https://hooks.slack.com/services/T/B/x" } });
    fireEvent.change(screen.getByLabelText("webhook address"), { target: { value: "https://example.com/hook" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/notifications", {
      method: "PUT", json: { slack_url: "https://hooks.slack.com/services/T/B/x", webhook_url: "https://example.com/hook" },
    });
    expect((await screen.findByTestId("webhook-secret")).textContent).toBe("whsec_shown_once");
    expect((screen.getByLabelText("Slack webhook address") as HTMLInputElement).value).toBe(""); // never shown back
  });

  it("offers a test only when something would be sent", async () => {
    apiFetch.mockResolvedValueOnce({ ...stored, email: { enabled: true, to: [], available: false } }); // on, but no mail server
    renderIt();
    expect(((await screen.findByRole("button", { name: "Send a test" })) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    apiFetch.mockResolvedValueOnce({ ...stored, email: { enabled: true, to: [], available: true } });
    renderIt();
    expect(((await screen.findByRole("button", { name: "Send a test" })) as HTMLButtonElement).disabled).toBe(false);
  });

  it("saves a Teams address without showing it back", async () => {
    renderIt();
    const url = "https://prod-1.westeurope.logic.azure.com/workflows/x";
    const box = await screen.findByLabelText<HTMLInputElement>("Teams webhook address");
    fireEvent.change(box, { target: { value: url } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/notifications", { method: "PUT", json: { teams_url: url } });
    expect(box.value).toBe("");
  });

  it("opts in to weekly run digests (off until an admin ticks it)", async () => {
    renderIt();
    const box = await screen.findByLabelText("send weekly run digests") as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/notifications", { method: "PUT", json: { digest: true } });
  });

  it("opts in to Approve and Deny links (off until an admin ticks it)", async () => {
    renderIt();
    const box = await screen.findByLabelText("approve and deny links") as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/notifications", { method: "PUT", json: { actions: true } });
  });

  it("says in plain words what a link in an e-mail does, as the server or the limits have it", async () => {
    renderIt();
    expect((await screen.findByTestId("approval-links")).textContent).toContain("works for whoever holds the message");
    cleanup();
    for (const [links, words] of [["open", "opens the item in the Inbox, where the person signs in"], ["off", "messages carry none"]]) {
      apiFetch.mockImplementationOnce(async () => ({ ...stored, approval_links: links }));
      renderIt();
      const said = (await screen.findByTestId("approval-links")).textContent;
      expect(said).toContain(words);
      expect(said).not.toContain("whoever holds");
      cleanup();
    }
  });

  it("sends a test and says how each channel went", async () => {
    renderIt();
    fireEvent.change(await screen.findByLabelText("Slack webhook address"), { target: { value: "https://hooks.slack.com/services/T/B/x" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send a test" })); });
    expect((await screen.findByLabelText("test results")).textContent).toContain("Slack: failed: hooks.slack.com answered HTTP 404");
  });

  it("says why a test was not sent, and no longer what an earlier one did", async () => {
    apiFetch.mockResolvedValueOnce({ ...stored, slack: true });
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Send a test" }));
    expect(await screen.findByText(/hooks.slack.com answered HTTP 404/)).toBeTruthy();
    apiFetch.mockRejectedValueOnce(new Error("too many tests, wait a minute"));
    fireEvent.click(screen.getByRole("button", { name: "Send a test" }));
    expect((await screen.findByRole("alert")).textContent).toBe("too many tests, wait a minute");
    expect(screen.queryByText(/answered HTTP 404/)).toBeNull();
  });
});
