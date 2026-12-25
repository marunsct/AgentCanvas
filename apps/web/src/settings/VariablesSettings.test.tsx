// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const builder = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ apiFetch }));
vi.mock("../api/session", () => ({ useCan: () => builder.is }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));

const ROWS = [
  { name: "CRM_URL", environment: null, value: "https://crm.dev.example", updated_at: "" },
  { name: "CRM_URL", environment: "prod", value: "https://crm.example", updated_at: "" },
];
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) =>
  init?.method ? {} : path === "/org/settings" ? { offered_environments: ["dev", "prod"] } : ROWS);

const { VariablesSettings, rowChanges } = await import("./VariablesSettings");

afterEach(() => { cleanup(); apiFetch.mockClear(); builder.is = true; });

const renderIt = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><VariablesSettings /></QueryClientProvider>);

describe("Settings › Variables", () => {
  it("shows one row per variable and a cell per environment, empty where the value for every environment applies", async () => {
    renderIt();
    expect(((await screen.findByLabelText("CRM_URL every environment")) as HTMLInputElement).value).toBe("https://crm.dev.example");
    expect((screen.getByLabelText("CRM_URL prod") as HTMLInputElement).value).toBe("https://crm.example");
    expect((screen.getByLabelText("CRM_URL dev") as HTMLInputElement).value).toBe("");
    expect(screen.getByLabelText("CRM_URL dev").getAttribute("placeholder")).toBe("same as every environment");
  });

  it("saves the cells typed in: a new value is set for its environment, an emptied one goes", async () => {
    renderIt();
    fireEvent.change(await screen.findByLabelText("CRM_URL dev"), { target: { value: "https://crm.test.example" } });
    fireEvent.change(screen.getByLabelText("CRM_URL prod"), { target: { value: "" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "save CRM_URL" })); });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/variables/CRM_URL?environment=dev", { method: "PUT", json: { value: "https://crm.test.example" } });
    expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/variables/CRM_URL?environment=prod", { method: "DELETE" });
    expect(apiFetch).not.toHaveBeenCalledWith("/projects/prj_default/variables/CRM_URL", expect.anything());
  });

  it("works out only what changed", () => {
    const k = (n: string, e: string) => `${n}\u0000${e}`;
    expect(rowChanges(ROWS, "CRM_URL", { [k("CRM_URL", "")]: "https://crm.dev.example" }, ["prod"])).toEqual([]);
    expect(rowChanges(ROWS, "CRM_URL", { [k("CRM_URL", "dev")]: "" }, ["dev"])).toEqual([]); // empty and unset: nothing
    expect(rowChanges([], "REGION", { [k("REGION", "")]: "eu" }, [])).toEqual([{ env: "", value: "eu" }]);
  });

  it("a viewer sees the values and cannot change them", async () => {
    builder.is = false;
    renderIt();
    expect(((await screen.findByLabelText("CRM_URL prod")) as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "save CRM_URL" })).toBeNull();
  });
});
