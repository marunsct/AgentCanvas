// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { triage } from "../test/fixtures";

let deployments: { id: string; environment: string; semver: string; active: boolean }[] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  ApiError: class extends Error {},
  apiDownload: vi.fn(),
  apiFetch: vi.fn(async (path: string) => (path.endsWith("/deployments") ? deployments : [])),
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("./PublishSection", () => ({ PublishSection: () => <p>publish section</p> }));
vi.mock("./ShareSection", () => ({ ShareSection: ({ deployment }: { deployment: { environment: string } }) => <p>share {deployment.environment}</p> }));
vi.mock("./TriggersSection", () => ({ TriggersSection: () => <p>triggers section</p> }));
vi.mock("./ExportSection", () => ({ ExportSection: () => <p>export section</p> }));
vi.mock("./AgentSpec", () => ({ AgentSpecExport: () => null }));
vi.mock("./GoLive", () => ({ GoLive: () => <p data-testid="go-live">go-live checklist</p> }));
vi.mock("./ContractSection", () => ({ ContractSection: () => null }));

const { useEditor } = await import("../editor/store");
const { useUi } = await import("../editor/ui");
const { PublishDrawer } = await import("./PublishDrawer");
const { VersionsPanel } = await import("./VersionsPanel");

const withQueries = (ui: ReactNode) =>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>;

beforeEach(() => {
  deployments = [];
  useEditor.setState({ wf: triage(), workflowId: "wf_1" });
  useUi.getState().setPublish(null);
});
afterEach(cleanup);

describe("the Publish drawer", () => {
  it("is closed until the Publish button opens it, on Publish & API", () => {
    render(withQueries(<PublishDrawer />));
    expect(screen.queryByRole("dialog", { name: "Publish" })).toBeNull();
    act(() => useUi.getState().setPublish("api"));
    expect(screen.getByRole("tab", { name: "Publish & API", selected: true })).toBeTruthy();
    expect(screen.getByRole("tabpanel").textContent).toBe("publish section");
    expect(screen.getByTestId("go-live")).toBeTruthy(); // the Go-live checklist sits over every tab (HELP-8)
  });

  it("has a tab each for sharing, triggers and export", async () => {
    deployments = [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    act(() => useUi.getState().setPublish("api"));
    render(withQueries(<PublishDrawer />));
    fireEvent.click(screen.getByRole("tab", { name: "Share & embed" }));
    expect(await screen.findByText("share prod")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Triggers & schedules" }));
    expect(screen.getByText("triggers section")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Export" }));
    expect(screen.getByText("export section")).toBeTruthy();
  });

  it("says to publish first when nothing is live to share", async () => {
    act(() => useUi.getState().setPublish("share"));
    render(withQueries(<PublishDrawer />));
    expect((await screen.findByTestId("share-none")).textContent).toMatch(/publish the workflow first/);
    fireEvent.click(screen.getByRole("button", { name: "Go to Publish & API" }));
    expect(useUi.getState().publish).toBe("api");
  });

  it("closes with Escape and with its close button", () => {
    act(() => useUi.getState().setPublish("api"));
    render(withQueries(<PublishDrawer />));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useUi.getState().publish).toBeNull();
    act(() => useUi.getState().setPublish("export"));
    fireEvent.click(screen.getByRole("button", { name: "close Publish" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("is a modal: focus stays inside it, and Escape on a list closes the list, not the drawer", () => {
    act(() => useUi.getState().setPublish("api"));
    render(withQueries(<><button type="button">outside</button><PublishDrawer /></>));
    const drawer = screen.getByRole("dialog", { name: "Publish" });
    expect(drawer.getAttribute("aria-modal")).toBe("true");
    const inside = [...drawer.querySelectorAll<HTMLElement>("button, [tabindex]:not([tabindex='-1'])")];
    const last = inside[inside.length - 1];
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(drawer.contains(document.activeElement)).toBe(true); // back to its first control, not "outside"
    expect(document.activeElement).toBe(inside[0]);
    fireEvent.keyDown(inside[0], { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);

    const select = document.createElement("select");
    drawer.appendChild(select);
    fireEvent.keyDown(select, { key: "Escape" });
    expect(useUi.getState().publish).toBe("api");
  });

  it("is where publishing moved: the Versions tab keeps history and points to it", async () => {
    render(withQueries(<VersionsPanel />));
    expect(screen.queryByText("publish section")).toBeNull();
    expect(screen.queryByText("triggers section")).toBeNull();
    expect(screen.queryByText("export section")).toBeNull();
    fireEvent.click(screen.getByTestId("versions-open-publish"));
    expect(useUi.getState().publish).toBe("api");
  });
});
