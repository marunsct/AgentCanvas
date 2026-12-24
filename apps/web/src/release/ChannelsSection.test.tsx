// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DeploymentOut, SlackOut } from "../api/generated";
import { ChannelsSection } from "./ChannelsSection";

const server: { slack: SlackOut; calls: { method: string; json?: Record<string, unknown> }[] } = {
  slack: {} as SlackOut, calls: [],
};
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (_path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") server.calls.push({ method, json: init?.json });
    if (method === "DELETE") {
      server.slack = { deployment_id: "d1", connected: false } as SlackOut;
      return undefined;
    }
    if (method === "PUT") {
      const body = init?.json ?? {};
      const made = server.slack.connected ? server.slack : { ...ready(), status: "new", token_set: false, secret_set: false, team_name: null };
      server.slack = {
        ...made,
        ...("enabled" in body ? { enabled: body.enabled as boolean } : {}),
        ...("approvals" in body ? { approvals: body.approvals as boolean } : {}),
        ...("bot_token" in body ? { token_set: true, status: "ready", team_name: "Acme" } : {}),
        ...("signing_secret" in body ? { secret_set: true } : {}),
      };
    }
    return server.slack;
  }),
}));
const confirm = vi.fn(async () => true);
vi.mock("../ui/dialog", () => ({ confirmDialog: () => confirm() }));

afterEach(() => { cleanup(); server.calls = []; });

const deployment = { id: "d1", environment: "prod" } as DeploymentOut;

function ready(): SlackOut {
  return {
    deployment_id: "d1", connected: true, id: "chb_1", enabled: true, status: "ready", last_error: null, token_set: true,
    secret_set: true, approvals: true, team_id: "T1", team_name: "Acme", bot_user_id: "UBOT",
    events_url: "https://canvas.example.com/api/v1/channels/slack/chb_1/events",
    interactions_url: "https://canvas.example.com/api/v1/channels/slack/chb_1/interactions",
    manifest: { display_information: { name: "Helpdesk" } }, updated_at: null,
  };
}

function section(slack: SlackOut) {
  server.slack = slack;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><ChannelsSection deployment={deployment} /></QueryClientProvider>);
}

describe("ChannelsSection (HELP-5a)", () => {
  it("sets up Slack: the manifest and addresses to paste, then the token and the secret", async () => {
    section({ deployment_id: "d1", connected: false } as SlackOut);
    await act(async () => { fireEvent.click(await screen.findByTestId("slack-d1-start")); });
    await waitFor(() => expect(server.calls).toEqual([{ method: "PUT", json: {} }]));
    expect((await screen.findByTestId("slack-d1-manifest")).textContent).toContain('"name": "Helpdesk"');
    expect(screen.getByTestId("slack-d1-events").textContent).toContain("/v1/channels/slack/chb_1/events");
    expect(screen.getByTestId("slack-d1-status").textContent).toContain("Waiting for the bot token");
    const token = screen.getByLabelText(/^Bot token/) as HTMLInputElement;
    expect(token.type).toBe("password");
    fireEvent.change(token, { target: { value: " xoxb-123-abc " } });
    fireEvent.change(screen.getByLabelText(/^Signing secret/), { target: { value: "s3cr3t" } });
    await act(async () => { fireEvent.click(screen.getByText("Save")); });
    await waitFor(() => expect(server.calls[1]).toEqual({ method: "PUT", json: { bot_token: "xoxb-123-abc", signing_secret: "s3cr3t" } }));
    expect(await screen.findByText("Saved: Slack accepted the token.")).toBeTruthy();
    expect((screen.getByLabelText(/^Bot token/) as HTMLInputElement).value).toBe(""); // never kept on the page
    expect(screen.getByTestId("slack-d1-status").textContent).toContain("Ready · workspace Acme");
  });

  it("switches answers and Slack approvals off, and removes the app after asking", async () => {
    section(ready());
    await act(async () => { fireEvent.click(await screen.findByTestId("slack-d1-approvals")); });
    await waitFor(() => expect(server.calls).toEqual([{ method: "PUT", json: { approvals: false } }]));
    await act(async () => { fireEvent.click(screen.getByTestId("slack-d1-enabled")); });
    await waitFor(() => expect(server.calls[1]).toEqual({ method: "PUT", json: { enabled: false } }));
    await act(async () => { fireEvent.click(screen.getByTestId("slack-d1-remove")); });
    await waitFor(() => expect(server.calls[2]).toEqual({ method: "DELETE", json: undefined }));
    expect(confirm).toHaveBeenCalled();
    expect(await screen.findByTestId("slack-d1-start")).toBeTruthy();
    // still open: closed, it hid both the message and the way back
    expect((screen.getByTestId("slack-section-prod") as HTMLDetailsElement).open).toBe(true);
  });

  it("shows why Slack is not working", async () => {
    section({ ...ready(), status: "error", last_error: "the bot token was revoked: reinstall the app" });
    expect((await screen.findByTestId("slack-d1-status")).textContent).toContain("Not working · workspace Acme · the bot token was revoked");
  });
});
