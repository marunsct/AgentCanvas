// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isRunOnly, useMe, type Me } from "../api/session";
import { AppShell } from "./AppShell";

vi.mock("../api/client", () => ({ apiFetch: vi.fn(async () => []) }));

afterEach(cleanup);

const me = (role: Me["role"], permissions?: string[]): Me => ({ id: "u", email: "u@example.com", org_id: "o", role, memberships: { o: role }, permissions });

function shell() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/apps"]}><Routes><Route element={<AppShell />}><Route path="/apps" element={<p>apps</p>} /></Route></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the app bar for someone who only runs apps (HELP-6)", () => {
  it("knows who only runs apps", () => {
    expect(isRunOnly(me("user", ["apps.use"]))).toBe(true);
    expect(isRunOnly(me("user"))).toBe(true); // before /me lists permissions: by the role
    expect(isRunOnly(me("viewer", ["apps.use", "workspace.read"]))).toBe(false);
    expect(isRunOnly(me("admin"))).toBe(false);
    expect(isRunOnly(me("viewer", []))).toBe(false); // a custom role without apps either: not shown the apps bar
  });

  it("shows a run-only user Apps and their own menu, no project or builder pages", () => {
    useMe.setState({ me: me("user", ["apps.use"]), loaded: true });
    shell();
    expect(screen.getByTestId("apps-link")).toBeTruthy();
    expect(screen.queryByTestId("workflows-link")).toBeNull();
    expect(screen.queryByTestId("project-switcher")).toBeNull();
    expect(screen.queryByTestId("settings-link")).toBeNull();
    expect(screen.getByTestId("me")).toBeTruthy();
  });

  it("gives everyone else Apps beside the other pages", () => {
    useMe.setState({ me: me("builder", ["apps.use", "workspace.read", "workflow.edit"]), loaded: true });
    shell();
    expect(screen.getByTestId("apps-link")).toBeTruthy();
    expect(screen.getByTestId("workflows-link")).toBeTruthy();
    expect(screen.getByTestId("project-switcher")).toBeTruthy();
  });
});

describe("the operator console's link (OPS-7b)", () => {
  it("is in the person's menu for the service's operators only, whatever their role", () => {
    for (const [who, shown] of [[{ ...me("admin"), operator: false }, false], [{ ...me("user", ["apps.use"]), operator: true }, true]] as const) {
      useMe.setState({ me: who, loaded: true });
      shell();
      fireEvent.click(screen.getByTestId("me"));
      expect(Boolean(screen.queryByTestId("operator-link"))).toBe(shown);
      if (shown) expect(screen.getByTestId("operator-link").getAttribute("href")).toBe("/operator");
      cleanup();
    }
  });
});
