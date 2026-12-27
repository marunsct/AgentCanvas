// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useMe } from "../api/session";

vi.mock("../operator/api", async (load) => ({
  ...(await load<typeof import("../operator/api")>()), listOrgs: async () => ({ orgs: [], next: null }),
}));
const { consoleRoutes } = await import("./App");

afterEach(cleanup);

describe("the app for an operator whose own organisation is closed", () => {
  it("is the operator console at any address, and says why", async () => {
    useMe.setState({ loaded: true, me: { id: "usr_o", email: "o@example.com", org_id: "org_a", role: "builder", memberships: { org_a: "builder" }, operator: true, org_closed: "suspended: a test" } });
    const router = createMemoryRouter(consoleRoutes, { initialEntries: ["/runs"] });
    render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider>);
    expect(await screen.findByRole("heading", { name: "Organisations" })).toBeTruthy();
    expect(router.state.location.pathname).toBe("/operator");
    expect(screen.getByTestId("console-only").textContent).toContain("suspended: a test");
  });
});
