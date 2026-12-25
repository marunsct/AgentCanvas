// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { manifests, triage } from "../test/fixtures";

/** A viewer: reads everything, changes nothing (the server answers 403 to any edit). */
vi.mock("../api/session", () => ({ can: () => false, canOrg: () => false, useCan: () => false, useCanOrg: () => false, ME: { role: "viewer" } }));
vi.mock("../api/client", () => ({
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string) => path.endsWith("/test-cases")
    ? [{ id: "tc_1", name: "greets", input: {}, assertions: [], last_result: null }] : new Promise(() => undefined)),
}));

const { useEditor } = await import("../editor/store");
const { Inspector } = await import("./Inspector");
const { ConfigForm } = await import("./ConfigForm");
const { TestsPanel } = await import("../release/TestsPanel");

const dispatch = vi.fn();
beforeEach(() => { dispatch.mockClear(); useEditor.setState({ wf: triage(), dispatch, selected: "n_cls", diagnostics: [] }); });
afterEach(cleanup);
const withQueries = (ui: ReactNode) => <QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>;

describe("a viewer gets no edit controls that fail on use", () => {
  it("sees the block's name and label read-only, and no Delete or breakpoint", () => {
    render(withQueries(<Inspector />));
    const name = screen.getByLabelText("block name") as HTMLInputElement;
    expect(name.readOnly).toBe(true);
    expect((screen.getByLabelText("block label") as HTMLInputElement).readOnly).toBe(true);
    fireEvent.blur(name, { target: { value: "other" } });
    expect(dispatch).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Delete/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /breakpoint/ })).toBeNull();
  });

  it("sees the settings form read-only", () => {
    const el = { id: "x", type: "mw.model_call_limit", name: "x", config: {} } as never;
    const { container } = render(<ConfigForm element={el} manifest={manifests.get("mw.model_call_limit")!} isResource={false} readonly />);
    const runLimit = container.querySelector<HTMLInputElement>("input[id$='run_limit']")!;
    expect(runLimit.readOnly || runLimit.disabled).toBe(true);
    fireEvent.change(runLimit, { target: { value: "5" } });
    expect(dispatch).not.toHaveBeenCalled();
  });

  it("sees the test cases but cannot run, record or delete them", async () => {
    render(withQueries(<TestsPanel />));
    expect(await screen.findByTestId("case-greets")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Run tests/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Record as test" })).toBeNull();
    expect(screen.queryByRole("button", { name: "delete test greets" })).toBeNull();
  });
});
