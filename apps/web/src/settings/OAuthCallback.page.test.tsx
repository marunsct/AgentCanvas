// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { OAuthCallback } = await import("./OAuthCallback");

afterEach(() => { cleanup(); apiFetch.mockReset(); history.replaceState(null, "", "/"); });

function come(search: string) {
  history.replaceState(null, "", `/oauth/callback${search}`);
  const router = createMemoryRouter([
    { path: "/oauth/callback", element: <OAuthCallback /> }, { path: "/workflows/:id", element: <p>The workflow</p> }, { path: "/", element: <p>Home</p> },
  ], { initialEntries: ["/oauth/callback"] });
  render(<StrictMode><QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider></StrictMode>);
  return router;
}

describe("coming back from a sign-in", () => {
  it("uses the code once, takes it out of the address and returns to where the person was", async () => {
    apiFetch.mockResolvedValue({ connection: { host: "mcp.example.com" }, return_to: "/workflows/wf_1" });
    const router = come("?code=abc&state=xyz");
    expect(location.search).toBe("");
    await screen.findByText("The workflow");
    expect(apiFetch).toHaveBeenCalledTimes(1);
    expect(apiFetch).toHaveBeenCalledWith("/connections/callback", { method: "POST", json: { code: "abc", state: "xyz" } });
    expect(router.state.historyAction).toBe("REPLACE"); // Back does not come here again
  });

  it("says why it did not work, with a way on", async () => {
    apiFetch.mockRejectedValue(new Error("this sign-in took too long"));
    come("?code=abc&state=xyz");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("this sign-in took too long"));
    expect(screen.getByRole("link").getAttribute("href")).toBe("/settings/connections");
  });

  it("asks the server nothing when the person said no", async () => {
    come("?error=access_denied");
    expect((await screen.findByRole("alert")).textContent).toContain("access_denied");
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
