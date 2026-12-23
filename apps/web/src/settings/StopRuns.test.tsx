// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
const dialog = vi.hoisted(() => ({ promptDialog: vi.fn(), confirmDialog: vi.fn(), toast: vi.fn() }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ can: () => admin.is, canOrg: () => admin.is, useCan: () => admin.is, useCanOrg: () => admin.is, ME: { role: "admin" } }));
vi.mock("../ui/dialog", () => dialog);

const { StopRuns } = await import("./StopRuns");

afterEach(() => { cleanup(); apiFetch.mockReset(); dialog.promptDialog.mockReset(); dialog.confirmDialog.mockReset(); dialog.toast.mockReset(); admin.is = true; });

/** GET /org/runs/holds answers `holds`; anything else answers `out`. */
function answer(out: unknown, holds: unknown[] = []) {
  apiFetch.mockImplementation((path: string, init?: { method?: string }) => Promise.resolve(path === "/org/runs/holds" && !init ? holds : out));
}

function renderIt() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><StopRuns /></QueryClientProvider>);
}

describe("Settings › Organisation › Stop all runs", () => {
  it("asks for a reason, stops the runs and says how many", async () => {
    dialog.promptDialog.mockResolvedValue("  agent looping  ");
    answer({ stopping: ["run_a", "run_b"], cancelled: ["run_c"] });
    renderIt();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Stop all runs…" })); });
    expect(dialog.promptDialog.mock.calls[0][0]).toMatchObject({ danger: true, input: { required: true } });
    expect(apiFetch).toHaveBeenCalledWith("/org/runs/stop", { method: "POST", json: { reason: "agent looping" } });
    expect(dialog.toast).toHaveBeenCalledWith("Stopping 3 runs");
  });

  it("does nothing when cancelled", async () => {
    dialog.promptDialog.mockResolvedValue(null);
    answer({});
    renderIt();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Stop all runs…" })); });
    expect(apiFetch).not.toHaveBeenCalledWith("/org/runs/stop", expect.anything());
  });

  it("holds new runs too when asked, and releases a hold", async () => {
    dialog.promptDialog.mockResolvedValue("leak");
    dialog.confirmDialog.mockResolvedValue(true);
    const held = { id: "rhd_1", scope: "org", target_id: null, reason: "leak", until: null, created_by: "u", created_at: "2026-12-24T00:00:00Z" };
    answer({ stopping: [], cancelled: [], hold: held }, [held]);
    renderIt();
    expect(await screen.findByText(/All new runs are held/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Also hold new runs/ }));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Stop all runs…" })); });
    expect(dialog.promptDialog.mock.calls[0][0]).toMatchObject({ confirm: "Stop and hold" });
    expect(apiFetch).toHaveBeenCalledWith("/org/runs/stop", { method: "POST", json: { reason: "leak", hold: true } });
    expect(dialog.toast).toHaveBeenCalledWith("No runs were in flight; new runs are held");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Release" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/runs/holds/rhd_1", { method: "DELETE" });
  });

  it("is not shown to someone who is not an admin", () => {
    admin.is = false;
    renderIt();
    expect(screen.queryByRole("button", { name: "Stop all runs…" })).toBeNull();
  });
});
