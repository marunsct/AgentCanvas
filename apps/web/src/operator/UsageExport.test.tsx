// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
const apiDownload = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ API_BASE: "/api/v1", apiFetch, apiDownload, ApiError: class extends Error {} }));

const { UsageExport, totals } = await import("./UsageExport");
const { bytes, thisMonth, usageQuery } = await import("./api");

const row = (org: string, over: Record<string, unknown> = {}) => ({
  org_id: org, org_name: org.toUpperCase(), runs: 2, tokens_in: 100, tokens_out: 50, cost_usd: 0.5, other_calls: 1,
  other_tokens_in: 10, other_tokens_out: 5, other_cost_usd: 0.25, total_cost_usd: 0.75, ...over,
});

afterEach(() => { cleanup(); apiFetch.mockReset(); apiDownload.mockReset(); });

function renderAt(path = "/operator/usage") {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><Routes><Route path="/operator/usage" element={<UsageExport />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the operator console › usage and chargeback", () => {
  it("asks for whole UTC days, the last one included", () => {
    expect(usageQuery({ since: "2026-12-01", until: "2026-12-31" }, "day", null))
      .toBe("/operator/usage?since=2026-12-01T00%3A00%3A00Z&until=2027-01-01T00%3A00%3A00Z&group_by=day&format=json");
    expect(usageQuery({ since: "2026-02-01", until: "2026-02-28" }, "org", "org_a", "csv")).toContain("until=2026-03-01T00%3A00%3A00Z&group_by=org&format=csv&org_id=org_a");
    expect(thisMonth(new Date("2026-12-24T23:59:00Z"))).toEqual({ since: "2026-12-01", until: "2026-12-24" });
    expect([bytes(0), bytes(1536), bytes(5 * 1024 ** 3)]).toEqual(["0 B", "1.5 KB", "5.0 GB"]);
  });

  it("shows this month per organisation with a total, and per project when asked", async () => {
    apiFetch.mockResolvedValue({ rows: [row("org_a"), row("org_b", { runs: 3, total_cost_usd: 1.25, cost_usd: 1 })] });
    renderAt();
    expect(await screen.findByText("ORG_B")).toBeTruthy();
    expect(apiFetch.mock.calls[0][0]).toMatch(/^\/operator\/usage\?since=\d{4}-\d{2}-01T00%3A00%3A00Z&until=.*&group_by=org&format=json$/);
    expect(screen.getByTestId("usage-total").textContent).toBe("Total5300$1.502$0.50$2.00");
    apiFetch.mockResolvedValue({ rows: [row("org_a", { project_id: "prj_1", project_name: "Support bot" })] });
    fireEvent.change(screen.getByLabelText("per"), { target: { value: "project" } });
    fireEvent.change(screen.getByLabelText("from"), { target: { value: "2026-11-01" } });
    fireEvent.change(screen.getByLabelText("to"), { target: { value: "2026-11-30" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Show" })); });
    expect(apiFetch).toHaveBeenLastCalledWith(
      "/operator/usage?since=2026-11-01T00%3A00%3A00Z&until=2026-12-01T00%3A00%3A00Z&group_by=project&format=json");
    expect(await screen.findByText("Support bot")).toBeTruthy();
  });

  it("downloads the CSV for the period and organisation chosen", async () => {
    apiFetch.mockResolvedValue({ rows: [] });
    renderAt("/operator/usage?org_id=org_a");
    expect(await screen.findByText("Nothing was used in this period.")).toBeTruthy();
    expect(apiFetch.mock.calls[0][0]).toContain("&org_id=org_a");
    fireEvent.change(screen.getByLabelText("from"), { target: { value: "2026-10-01" } });
    fireEvent.change(screen.getByLabelText("to"), { target: { value: "2026-10-31" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Download CSV" })); });
    expect(apiDownload).toHaveBeenCalledWith(
      "/operator/usage?since=2026-10-01T00%3A00%3A00Z&until=2026-11-01T00%3A00%3A00Z&group_by=org&format=csv&org_id=org_a",
      "usage-org-2026-10-01-2026-10-31.csv");
  });

  it("refuses a period that ends before it starts", async () => {
    apiFetch.mockResolvedValue({ rows: [] });
    renderAt();
    fireEvent.change(screen.getByLabelText("from"), { target: { value: "2026-12-10" } });
    fireEvent.change(screen.getByLabelText("to"), { target: { value: "2026-12-01" } });
    expect((screen.getByRole("button", { name: "Show" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Download CSV" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("adds the rows up", () => {
    expect(totals([row("a"), row("b")] as never)).toEqual({ runs: 4, tokens: 300, cost: 1, otherCalls: 2, otherCost: 0.5, total: 1.5 });
  });
});
