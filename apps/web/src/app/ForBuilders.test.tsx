// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Me, useMe } from "../api/session";

const { routes } = await import("./App");
const asked = vi.fn(async () => new Response("[]", { headers: { "content-type": "application/json" } }));

beforeEach(() => { asked.mockClear(); vi.stubGlobal("fetch", asked); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function open(path: string, me: Partial<Me> = {}) {
  useMe.setState({ loaded: true, me: { id: "usr_u", email: "u@example.com", org_id: "org_a", role: "user", memberships: { org_a: "user" }, permissions: ["apps.use"], ...me } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}

describe("someone who only runs apps", () => {
  it.each(["/workflows/wf_1", "/workflows/wf_1/go-live", "/runs", "/live", "/playground", "/knowledge", "/tables", "/memory", "/events", "/workspace", "/evaluation", "/wizards"])(
    "is told %s is not for their role", async (path) => {
      open(path);
      expect(await screen.findByTestId("not-for-you")).toBeTruthy();
      expect(screen.getByRole("link", { name: "Go to your apps" }).getAttribute("href")).toBe("/apps");
    });

  it("keeps their own pages, and a page of a project that gives them more", async () => {
    const router = open("/");
    await screen.findByRole("heading", { name: /Apps/ });
    expect(router.state.location.pathname).toBe("/apps");
    cleanup();
    open("/evaluation", { project_permissions: ["apps.use", "workspace.read"] });
    await vi.waitFor(() => expect(document.querySelector("h1, h2")).toBeTruthy());
    expect(screen.queryByTestId("not-for-you")).toBeNull();
  });
});
