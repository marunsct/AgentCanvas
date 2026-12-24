// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DeploymentOut, TeamsOut } from "../api/generated";
import { TeamsSection } from "./TeamsSection";

const server: { teams: TeamsOut; calls: { method: string; json?: Record<string, unknown> }[] } = {
  teams: {} as TeamsOut, calls: [],
};
const download = vi.fn(async (..._args: unknown[]): Promise<void> => undefined);
vi.mock("../api/client", () => ({
  apiDownload: (...args: unknown[]) => download(...args),
  apiFetch: vi.fn(async (_path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") server.calls.push({ method, json: init?.json });
    if (method === "DELETE") {
      server.teams = { deployment_id: "d1", connected: false } as TeamsOut;
      return undefined;
    }
    if (method === "PUT") {
      const body = init?.json ?? {};
      const made = server.teams.connected ? server.teams : { ...ready(), status: "new", app_id: null, tenant_id: null, secret_set: false };
      server.teams = {
        ...made,
        ...("enabled" in body ? { enabled: body.enabled as boolean } : {}),
        ...("approvals" in body ? { approvals: body.approvals as boolean } : {}),
        ...("app_id" in body ? { app_id: body.app_id as string } : {}),
        ...("tenant_id" in body ? { tenant_id: body.tenant_id as string } : {}),
        ...("app_password" in body ? { secret_set: true, status: "ready" } : {}),
      };
    }
    return server.teams;
  }),
}));
const confirm = vi.fn(async () => true);
vi.mock("../ui/dialog", () => ({ confirmDialog: () => confirm() }));

afterEach(() => { cleanup(); server.calls = []; download.mockClear(); });

const deployment = { id: "d1", environment: "prod" } as DeploymentOut;
const APP = "11111111-2222-3333-4444-555555555555";

function ready(): TeamsOut {
  return {
    deployment_id: "d1", connected: true, id: "chb_2", enabled: true, status: "ready", last_error: null, app_id: APP,
    tenant_id: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", secret_set: true, approvals: true,
    messaging_url: "https://canvas.example.com/api/v1/channels/teams/chb_2/messages", updated_at: null,
  };
}

function section(teams: TeamsOut) {
  server.teams = teams;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><TeamsSection deployment={deployment} /></QueryClientProvider>);
}

describe("TeamsSection (HELP-5b)", () => {
  it("sets up Teams: the messaging endpoint to paste, then the App ID, tenant and secret, then the app to upload", async () => {
    section({ deployment_id: "d1", connected: false } as TeamsOut);
    await act(async () => { fireEvent.click(await screen.findByTestId("teams-d1-start")); });
    await waitFor(() => expect(server.calls).toEqual([{ method: "PUT", json: {} }]));
    expect((await screen.findByTestId("teams-d1-endpoint")).textContent).toContain("/v1/channels/teams/chb_2/messages");
    expect(screen.getByTestId("teams-d1-status").textContent).toContain("Waiting for the App ID");
    expect((screen.getByTestId("teams-d1-package") as HTMLButtonElement).disabled).toBe(true); // no App ID yet
    const secret = screen.getByLabelText(/^Client secret/) as HTMLInputElement;
    expect(secret.type).toBe("password");
    fireEvent.change(screen.getByLabelText(/^Microsoft App ID/), { target: { value: ` ${APP} ` } });
    fireEvent.change(screen.getByLabelText(/^Tenant ID/), { target: { value: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" } });
    fireEvent.change(secret, { target: { value: "Q~s3cr3t-value" } });
    await act(async () => { fireEvent.click(screen.getByText("Save")); });
    await waitFor(() => expect(server.calls[1]).toEqual({
      method: "PUT", json: { app_id: APP, tenant_id: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", app_password: "Q~s3cr3t-value" },
    }));
    expect(await screen.findByText("Saved: Microsoft signed the bot in.")).toBeTruthy();
    expect((screen.getByLabelText(/^Client secret/) as HTMLInputElement).value).toBe(""); // never kept on the page
    expect(screen.getByTestId("teams-d1-status").textContent).toContain(`Ready · App ID ${APP}`);
    await act(async () => { fireEvent.click(screen.getByTestId("teams-d1-package")); });
    expect(download).toHaveBeenCalledWith("/deployments/d1/channels/teams/package", "teams-app.zip");
  });

  it("switches answers and Teams approvals off, and removes the bot after asking", async () => {
    section(ready());
    await act(async () => { fireEvent.click(await screen.findByTestId("teams-d1-approvals")); });
    await waitFor(() => expect(server.calls).toEqual([{ method: "PUT", json: { approvals: false } }]));
    await act(async () => { fireEvent.click(screen.getByTestId("teams-d1-enabled")); });
    await waitFor(() => expect(server.calls[1]).toEqual({ method: "PUT", json: { enabled: false } }));
    await act(async () => { fireEvent.click(screen.getByTestId("teams-d1-remove")); });
    await waitFor(() => expect(server.calls[2]).toEqual({ method: "DELETE", json: undefined }));
    expect(confirm).toHaveBeenCalled();
    expect(await screen.findByTestId("teams-d1-start")).toBeTruthy();
  });

  it("shows why Teams is not working", async () => {
    section({ ...ready(), status: "error", last_error: "Microsoft did not accept the client secret" });
    expect((await screen.findByTestId("teams-d1-status")).textContent).toContain("Not working · App ID");
    expect(screen.getByTestId("teams-d1-status").textContent).toContain("did not accept the client secret");
  });
});
