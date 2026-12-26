// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DeploymentOut } from "../api/generated";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));

const { DeploymentLimits, limitOf } = await import("./DeploymentLimits");

afterEach(() => { cleanup(); apiFetch.mockReset(); });

const DEP = { id: "dep_1", environment: "prod" } as DeploymentOut;

describe("Publish › Limits for each end user", () => {
  it("reads an empty or non-positive box as no limit", () => {
    expect([limitOf(""), limitOf("0"), limitOf("-1"), limitOf("abc"), limitOf("2.5")]).toEqual([null, null, null, null, 2.5]);
  });

  it("does not save 0 as no limit", async () => {
    apiFetch.mockImplementation(async (path: string) => path.endsWith("/run-limit")
      ? { max_concurrent_runs: null } : { requests_per_minute: 10, runs_per_day: null, usd_per_day: null });
    render(<QueryClientProvider client={new QueryClient()}><DeploymentLimits deployment={DEP} /></QueryClientProvider>);
    for (const label of ["Calls a minute", "USD a day", "Runs at once"]) {
      const box = await screen.findByLabelText(label) as HTMLInputElement;
      const was = box.value;
      fireEvent.change(box, { target: { value: "0" } });
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
      fireEvent.change(box, { target: { value: was } });
    }
    expect(apiFetch.mock.calls.some(([, i]) => i?.method === "PUT")).toBe(false);
  });

  it("shows the limits and saves every field", async () => {
    apiFetch.mockImplementation(async (path: string) => path.endsWith("/run-limit")
      ? { max_concurrent_runs: 2 } : { requests_per_minute: 10, runs_per_day: null, usd_per_day: null });
    render(<QueryClientProvider client={new QueryClient()}><DeploymentLimits deployment={DEP} /></QueryClientProvider>);
    const rpm = (await screen.findByLabelText("Calls a minute")) as HTMLInputElement;
    expect(rpm.value).toBe("10");
    expect(screen.getByText(/Limits for each end user: on/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("USD a day"), { target: { value: "0.5" } });
    fireEvent.change(rpm, { target: { value: "" } });
    const atOnce = screen.getByLabelText("Runs at once") as HTMLInputElement;
    expect(atOnce.value).toBe("2");  // for everyone together (OPS-4)
    fireEvent.change(atOnce, { target: { value: "" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save limits" })); });
    expect(apiFetch).toHaveBeenCalledWith("/deployments/dep_1/limits", {
      method: "PUT", json: { requests_per_minute: null, runs_per_day: null, usd_per_day: 0.5 },
    });
    expect(apiFetch).toHaveBeenLastCalledWith("/deployments/dep_1/run-limit", {
      method: "PUT", json: { max_concurrent_runs: null },
    });
  });
});
