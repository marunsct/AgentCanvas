// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const builder = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
const apiDownload = vi.hoisted(() => vi.fn(async () => undefined));
const answers = vi.hoisted(() => ({ prompts: [] as (string | null)[] }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch, apiDownload }));
vi.mock("../api/session", () => ({ useCan: () => builder.is }));
vi.mock("../ui/dialog", () => ({
  toast: vi.fn(), confirmDialog: vi.fn(async () => true), promptDialog: vi.fn(async () => answers.prompts.shift() ?? null),
}));

const LEADS = { id: "tbl_1", name: "Leads", columns: ["Name", "Email"], rows: 2, created_at: "2026-12-24T10:00:00Z", updated_at: "2026-12-24T10:00:00Z" };
const ROWS = { columns: ["Name", "Email"], total: 2, rows: [
  { id: "trw_2", values: { Name: "Bo", Score: "7" }, run_id: "run_2", step: "log_lead", created_at: "2026-12-24T10:00:00Z" },
  { id: "trw_1", values: { Name: "Ada", Email: "ada@example.com" }, run_id: "run_1", step: "log_lead", created_at: "2026-12-24T09:00:00Z" },
] };
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
  if (init?.method === "POST") return { ...LEADS, id: "tbl_2", name: "Tickets", rows: 0 };
  if (init?.method) return null;
  return path.includes("/rows") ? ROWS : [LEADS];
});

const { TablesPage, parseColumns } = await import("./TablesPage");

afterEach(() => { cleanup(); apiFetch.mockClear(); apiDownload.mockClear(); builder.is = true; });

const renderIt = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><TablesPage /></MemoryRouter></QueryClientProvider>);

describe("Tables", () => {
  it("shows the rows newest first, with every column a row has, and downloads the CSV", async () => {
    renderIt();
    const grid = await screen.findByTestId("table-rows");
    expect([...grid.querySelectorAll("th")].map((th) => th.textContent)).toEqual(["Name", "Email", "Score", "Added", ""]);
    expect([...grid.querySelectorAll("tbody tr")].map((tr) => tr.querySelector("td")?.textContent)).toEqual(["Bo", "Ada"]);
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/tables/tbl_1/rows?limit=100");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Download CSV" })); });
    expect(apiDownload).toHaveBeenCalledWith("/projects/prj_default/tables/tbl_1/csv", "Leads.csv");
  });

  it("makes a table from a name and its columns, and empties one after asking", async () => {
    renderIt();
    await screen.findByTestId("table-rows");
    answers.prompts = ["Tickets", "Subject, Status, Subject"];
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "New table" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/tables", { method: "POST", json: { name: "Tickets", columns: ["Subject", "Status"] } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Empty" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/tables/tbl_1/rows", { method: "DELETE" });
  });

  it("asks before it removes a row, which cannot be undone", async () => {
    const { confirmDialog } = await import("../ui/dialog");
    vi.mocked(confirmDialog).mockResolvedValueOnce(false);
    renderIt();
    await screen.findByTestId("table-rows");
    const remove = () => act(async () => { fireEvent.click(screen.getByLabelText("remove row trw_1")); });
    const deletes = () => apiFetch.mock.calls.filter(([, init]) => init?.method === "DELETE").map(([path]) => path);
    await remove();
    expect(vi.mocked(confirmDialog).mock.lastCall?.[0]).toMatchObject({ body: "Ada, ada@example.com. This cannot be undone.", danger: true });
    expect(deletes()).toEqual([]);
    await remove();
    expect(deletes()).toEqual(["/projects/prj_default/tables/tbl_1/rows/trw_1"]);
  });

  it("does not ask for the rows of a table it has just deleted", async () => {
    const standard = apiFetch.getMockImplementation()!;
    let tables = [LEADS];
    apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
      if (init?.method === "DELETE") { tables = []; return null; }
      if (path.includes("/rows") && !tables.length) throw new Error("table not found");
      return path.includes("/rows") ? ROWS : tables;
    });
    renderIt();
    await screen.findByTestId("table-rows");
    apiFetch.mockClear();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Delete" })); });
    expect(await screen.findByTestId("tables-empty")).toBeTruthy();
    expect(apiFetch.mock.calls.map(([path]) => path)).toEqual(["/projects/prj_default/tables/tbl_1", "/projects/prj_default/tables"]);
    apiFetch.mockImplementation(standard);
  });

  it("lets a viewer read and download, not change", async () => {
    builder.is = false;
    renderIt();
    await screen.findByTestId("table-rows");
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeTruthy();
    for (const name of ["New table", "Rename", "Empty", "Delete"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByLabelText("remove row trw_1")).toBeNull();
  });

  it("reads columns typed with commas or on lines", () => {
    expect(parseColumns(" Name,Email\nScore,, Name ")).toEqual(["Name", "Email", "Score"]);
  });
});
