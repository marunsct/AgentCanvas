// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ apiFetch }));
vi.mock("../api/session", () => ({ useCanOrg: () => admin.is }));

const { RotationDue, whereOf } = await import("./RotationDue");

afterEach(() => { cleanup(); apiFetch.mockReset(); admin.is = true; });

const renderIt = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RotationDue /></QueryClientProvider>);

describe("Settings › Organisation › Security › Due for rotation", () => {
  it("lists what is due, where it is, never a value", async () => {
    const old = new Date(Date.now() - 100 * 86400_000).toISOString();
    apiFetch.mockResolvedValue({ days: 90, items: [
      { kind: "secret", id: "sec_1", name: "CRM_TOKEN", since: old, due_at: old, project_name: "Sales", environment: "prod" },
      { kind: "token", id: "tok_1", name: "laptop", since: old, due_at: old, email: "ada@example.com", prefix: "act_ab" },
      { kind: "deployment_key", id: "dky_1", name: "ci", since: old, due_at: old, project_name: "Sales", workflow_name: "Triage", environment: "prod" },
    ] });
    renderIt();
    expect((await screen.findByTestId("due-secret-CRM_TOKEN")).textContent).toContain("Sales · prod");
    expect(screen.getByTestId("due-token-laptop").textContent).toContain("ada@example.com's token");
    expect(screen.getByTestId("due-deployment_key-ci").textContent).toContain("Triage in Sales · prod");
    expect(apiFetch).toHaveBeenCalledWith("/org/rotation");
  });

  it("says when nothing is due, and is not shown to members who are not admins", async () => {
    apiFetch.mockResolvedValue({ days: 0, items: [] });
    renderIt();
    expect(await screen.findByText("Nothing is due.")).toBeTruthy();
    cleanup();
    admin.is = false;
    renderIt();
    expect(screen.queryByText("Due for rotation")).toBeNull();
    expect(whereOf({ kind: "token", id: "t", name: "x", since: "", due_at: "" })).toBe("a token");
  });
});
