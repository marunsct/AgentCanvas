// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ can: () => admin.is, canOrg: () => admin.is, useCan: () => admin.is, useCanOrg: () => admin.is, ME: { role: "admin" } }));

const none = { allow_local_mcp: null, approve_own_runs: null, public_run_summaries: null, rate_limit_per_deployment: null, rate_limit_per_webhook: null, rate_limit_per_project: null,
  rate_limit_per_share_client: null, max_concurrent_runs: null, max_run_seconds: null, max_token_days: null, audit_retention_days: null, memory_retention_days: null,
  max_actions_per_run: null, action_email_domains: null };
const server = { allow_local_mcp: true, approve_own_runs: true, public_run_summaries: true, rate_limit_per_deployment: 120, rate_limit_per_webhook: 120, rate_limit_per_project: 600,
  rate_limit_per_share_client: 30, max_concurrent_runs: 0, max_run_seconds: 21600, max_token_days: 0, audit_retention_days: 400, memory_retention_days: 0,
  max_actions_per_run: 50, action_email_domains: [] as string[] };
apiFetch.mockImplementation(async (_path: string, init?: { method?: string; json?: { limits: Record<string, unknown> } }) => {
  const own = { ...none, ...(init?.json?.limits ?? {}) };
  return { limits: { own, server, effective: { ...server, ...Object.fromEntries(Object.entries(own).filter(([, v]) => v !== null)) } } };
});

const { OrgLimits } = await import("./OrgLimits");

afterEach(() => { cleanup(); apiFetch.mockClear(); admin.is = true; });

function renderIt() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><OrgLimits /></QueryClientProvider>);
}

describe("Settings › Organisation › Limits", () => {
  it("chooses the organisation's language, any of them (HELP-12)", async () => {
    apiFetch.mockImplementationOnce(async () => ({
      limits: { own: none, server: { ...server, default_locale: "en" }, effective: { ...server, default_locale: "en" } },
    }));
    renderIt();
    const pick = await screen.findByLabelText("Language") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.value)).toEqual(["", "en", "de", "auto"]);
    expect(screen.getByTestId("applies-default_locale").textContent).toBe("English");
    fireEvent.change(pick, { target: { value: "de" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { default_locale: "de" } } });
  });

  it("narrows the MCP registry browser up to the server's choice, never past it", async () => {
    apiFetch.mockImplementationOnce(async () => ({
      limits: { own: none, server: { ...server, mcp_registry: "approved" }, effective: { ...server, mcp_registry: "approved" } },
    }));
    renderIt();
    const pick = await screen.findByLabelText("MCP registry browser") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.value)).toEqual(["", "off", "approved"]); // not "open": the server's is narrower
    expect(screen.getByTestId("applies-mcp_registry").textContent).toBe("approved connectors only");
    fireEvent.change(pick, { target: { value: "off" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { mcp_registry: "off" } } });
  });

  it("records more reads than the server, never fewer", async () => {
    apiFetch.mockImplementationOnce(async () => ({
      limits: { own: none, server: { ...server, audit_reads: "sensitive" }, effective: { ...server, audit_reads: "sensitive" } },
    }));
    renderIt();
    const pick = await screen.findByLabelText("Reads in the audit log") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.value)).toEqual(["", "sensitive", "all"]); // not "off": below the server's
    fireEvent.change(pick, { target: { value: "all" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { audit_reads: "all" } } });
  });

  it("switches run content encryption on, never off when the server has it on (SEC-8)", async () => {
    apiFetch.mockImplementationOnce(async () => ({
      limits: { own: none, server: { ...server, encrypt_run_content: false }, effective: { ...server, encrypt_run_content: false } },
    }));
    renderIt();
    const pick = await screen.findByLabelText("Encrypt run content") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.value)).toEqual(["", "on"]);
    expect(screen.getByTestId("applies-encrypt_run_content").textContent).toBe("off");
    fireEvent.change(pick, { target: { value: "on" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { encrypt_run_content: true } } });
    cleanup();
    apiFetch.mockImplementationOnce(async () => ({
      limits: { own: none, server: { ...server, encrypt_run_content: true }, effective: { ...server, encrypt_run_content: true } },
    }));
    renderIt();
    const locked = await screen.findByLabelText("Encrypt run content") as HTMLSelectElement;
    expect(locked.disabled).toBe(true);
    expect([...locked.options].map((o) => o.textContent)).toEqual(["On for every organisation"]);
  });

  it("sends only what changed, and shows what applies afterwards", async () => {
    renderIt();
    const project = await screen.findByLabelText("Runs per project") as HTMLInputElement;
    expect(project.placeholder).toBe("like the server");
    expect(project.max).toBe("600"); // a rate limit may be lowered, not raised
    fireEvent.change(project, { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Local MCP servers"), { target: { value: "off" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", {
      method: "PUT", json: { limits: { rate_limit_per_project: 50, allow_local_mcp: false } },
    });
    await waitFor(() => expect(screen.getByTestId("applies-rate_limit_per_project").textContent).toBe("50 a minute"));
    expect(screen.getByTestId("applies-allow_local_mcp").textContent).toBe("not allowed");
  });

  it("sets how many runs may be in flight at once", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-max_concurrent_runs")).textContent).toBe("no limit");
    fireEvent.change(screen.getByLabelText("Runs at once"), { target: { value: "4" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { max_concurrent_runs: 4 } } });
    await waitFor(() => expect(screen.getByTestId("applies-max_concurrent_runs").textContent).toBe("4 at once"));
  });

  it("lowers the longest a run may take, never above the server's", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-max_run_seconds")).textContent).toBe("21600 seconds a run");
    const longest = screen.getByLabelText("Longest run") as HTMLInputElement;
    expect(longest.max).toBe("21600");
    fireEvent.change(longest, { target: { value: "900" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { max_run_seconds: 900 } } });
    await waitFor(() => expect(screen.getByTestId("applies-max_run_seconds").textContent).toBe("900 seconds a run"));
  });

  it("can forbid approving your own runs", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-approve_own_runs")).textContent).toBe("allowed");
    fireEvent.change(screen.getByLabelText("Approving your own runs"), { target: { value: "off" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { approve_own_runs: false } } });
    await waitFor(() => expect(screen.getByTestId("applies-approve_own_runs").textContent).toBe("not allowed"));
  });

  it("can forbid run summary links that open without a sign-in", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-public_run_summaries")).textContent).toBe("allowed");
    fireEvent.change(screen.getByLabelText("Run summary links for anyone"), { target: { value: "off" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { public_run_summaries: false } } });
    await waitFor(() => expect(screen.getByTestId("applies-public_run_summaries").textContent).toBe("not allowed"));
  });

  it("caps how long API tokens live", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-max_token_days")).textContent).toBe("no limit");
    fireEvent.change(screen.getByLabelText("Longest API token lifetime"), { target: { value: "30" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", { method: "PUT", json: { limits: { max_token_days: 30 } } });
    await waitFor(() => expect(screen.getByTestId("applies-max_token_days").textContent).toBe("30 days"));
  });

  it("does not offer to switch local MCP on when the server forbids it", async () => {
    apiFetch.mockImplementationOnce(async () => ({ limits: { own: none, server: { ...server, allow_local_mcp: false }, effective: { ...server, allow_local_mcp: false } } }));
    renderIt();
    const select = await screen.findByLabelText("Local MCP servers") as HTMLSelectElement;
    expect(select.disabled).toBe(true);
    expect(select.textContent).toContain("Not allowed by the server");
  });

  it("lowers the actions a run may make and keeps Send email to some domains", async () => {
    renderIt();
    expect((await screen.findByTestId("applies-max_actions_per_run")).textContent).toBe("50 a run");
    expect(screen.getByTestId("applies-action_email_domains").textContent).toBe("any domain");
    expect((screen.getByLabelText("Actions per run") as HTMLInputElement).max).toBe("50");
    fireEvent.change(screen.getByLabelText("Actions per run"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Send email only to"), { target: { value: "Example.com, @partner.org" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/settings", {
      method: "PUT", json: { limits: { max_actions_per_run: 10, action_email_domains: ["example.com", "partner.org"] } },
    });
    await waitFor(() => expect(screen.getByTestId("applies-action_email_domains").textContent).toBe("example.com, partner.org"));
    expect((screen.getByLabelText("Send email only to") as HTMLInputElement).value).toBe("Example.com, @partner.org"); // as typed
  });

  it("is read-only for someone who is not an admin", async () => {
    admin.is = false;
    renderIt();
    expect((await screen.findByLabelText("Runs per project") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save limits" })).toBeNull();
  });
});
