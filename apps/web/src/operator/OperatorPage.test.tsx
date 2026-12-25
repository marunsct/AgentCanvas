// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useMe, type Me } from "../api/session";

const apiFetch = vi.hoisted(() => vi.fn());
const authFetch = vi.hoisted(() => vi.fn());
const mode = vi.hoisted(() => ({ matura: false, signIn: true }));
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1", apiFetch, authFetch, apiDownload: vi.fn(), ApiError: class extends Error {},
  failed: async (res: Response) => new Error(`HTTP ${res.status}`),
}));
vi.mock("../api/auth", () => ({ maturaMode: () => mode.matura, signInEnabled: () => mode.signIn }));

const { OperatorPage, TenantList } = await import("./OperatorPage");

const org = (id: string, name: string, status = "active") => ({ id, name, status, created_at: "2026-12-01T00:00:00Z", members: 2, projects: 1 });
const page = (orgs: unknown[], next: string | null = null) =>
  new Response(JSON.stringify(orgs), { status: 200, headers: { "content-type": "application/json", ...(next ? { "x-next-cursor": next } : {}) } });
const operator = (yes: boolean): Me => ({ id: "u1", email: "ops@example.com", org_id: "org_a", role: "user", memberships: { org_a: "user" }, operator: yes });

afterEach(() => { cleanup(); apiFetch.mockReset(); authFetch.mockReset(); mode.matura = false; mode.signIn = true; });

function renderAt(path = "/operator") {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/operator" element={<OperatorPage />}>
            <Route index element={<TenantList />} />
            <Route path="orgs/:id" element={<p data-testid="detail">detail</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the operator console (OPS-7b)", () => {
  it("is not opened for someone who is not an operator, and asks the API nothing", () => {
    useMe.setState({ me: operator(false), loaded: true });
    renderAt();
    expect(screen.getByTestId("operator-refused").textContent).toContain("AGENTCANVAS_OPERATOR_EMAILS");
    expect(authFetch).not.toHaveBeenCalled();
  });

  it("lists every organisation a page at a time and finds them by name", async () => {
    useMe.setState({ me: operator(true), loaded: true });
    authFetch.mockResolvedValueOnce(page([org("org_a", "Ops"), org("org_b", "Acme", "suspended")], "100"));
    renderAt();
    expect(await screen.findByText("Acme")).toBeTruthy();
    expect(authFetch).toHaveBeenLastCalledWith("/api/v1/operator/orgs?limit=100");
    expect(screen.getAllByTestId("org-status").map((b) => b.textContent)).toEqual(["active", "suspended"]);
    expect(screen.getByText("Acme").getAttribute("href")).toBe("/operator/orgs/org_b");
    authFetch.mockResolvedValueOnce(page([org("org_c", "Globex")]));
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Globex")).toBeTruthy();
    expect(authFetch).toHaveBeenLastCalledWith("/api/v1/operator/orgs?limit=100&cursor=100");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull(); // the last page
    authFetch.mockResolvedValueOnce(page([org("org_b", "Acme")]));
    fireEvent.change(screen.getByLabelText("find an organisation"), { target: { value: " acm " } });
    fireEvent.click(screen.getByRole("button", { name: "Find" }));
    await waitFor(() => expect(authFetch).toHaveBeenLastCalledWith("/api/v1/operator/orgs?limit=100&q=acm"));
  });

  it("makes an organisation with its first admin and opens it", async () => {
    useMe.setState({ me: operator(true), loaded: true });
    authFetch.mockResolvedValue(page([]));
    apiFetch.mockResolvedValueOnce(org("org_new", "Initech"));
    renderAt();
    fireEvent.change(await screen.findByLabelText("organisation name"), { target: { value: "Initech " } });
    fireEvent.change(screen.getByLabelText("first admin's email"), { target: { value: "boss@initech.example" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Create" })); });
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs", { method: "POST", json: { name: "Initech", admin_email: "boss@initech.example" } });
    expect(await screen.findByTestId("detail")).toBeTruthy();
  });

  it("makes none in Matura mode, where organisations come from Matura", async () => {
    mode.matura = true;
    useMe.setState({ me: operator(true), loaded: true });
    authFetch.mockResolvedValue(page([org("org_a", "Ops")]));
    renderAt();
    expect(await screen.findByText("Ops")).toBeTruthy();
    expect(screen.queryByLabelText("organisation name")).toBeNull();
  });

  it("moves the app into another organisation of the operator's (a support seat) with one request that names it", async () => {
    useMe.setState({ me: { ...operator(true), memberships: { org_a: "user", org_b: "viewer" }, org_names: { org_a: "Ops", org_b: "Acme" } }, loaded: true });
    authFetch.mockResolvedValue(page([]));
    apiFetch.mockResolvedValue({});
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    renderAt();
    expect(screen.getByTestId("acting-in").textContent).toContain("Ops");
    await act(async () => { fireEvent.change(screen.getByLabelText("work in organisation"), { target: { value: "org_b" } }); });
    expect(apiFetch).toHaveBeenCalledWith("/me", { headers: { "X-Org-Id": "org_b" } });
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    vi.unstubAllGlobals();
  });

  it("offers no switch with development sign-in, where there is one organisation", () => {
    mode.signIn = false;
    useMe.setState({ me: { ...operator(true), memberships: { org_a: "user", org_b: "viewer" } }, loaded: true });
    authFetch.mockResolvedValue(page([]));
    renderAt();
    expect(screen.queryByLabelText("work in organisation")).toBeNull();
  });
});
