// @vitest-environment jsdom
/** What a workflow is carried in and out with: an import file, a pack, an Agent Spec file, and its contract. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
const apiDownload = vi.hoisted(() => vi.fn<(path: string, name: string) => Promise<void>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch, apiDownload }));
const { FileImport } = await import("./Import");
const { PackExport, packQuery } = await import("./PackExport");
const { AgentSpecExport } = await import("./AgentSpec");
const { ContractSection } = await import("./ContractSection");
const { useMe } = await import("../api/session");

const as = (role: "admin" | "builder") => useMe.setState((s) => ({ me: { ...s.me, role } }));
beforeEach(() => { as("admin"); apiFetch.mockResolvedValue({}); apiDownload.mockResolvedValue(undefined); });
afterEach(() => { cleanup(); apiFetch.mockReset(); apiDownload.mockReset(); as("admin"); });
const show = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("importing a file", () => {
  const pick = (name: string, text: string) => fireEvent.change(screen.getByLabelText("Import a file…"), { target: { files: [new File([text], name)] } });
  const body = async () => { await waitFor(() => expect(apiFetch).toHaveBeenCalled()); return apiFetch.mock.calls.at(-1)![1]!.json; };

  it("sends JSON as it is, and names the workflow after the file only when the file does not", async () => {
    const onDone = vi.fn();
    show(<FileImport projectId="p1" onDone={onDone} />);
    pick("my-flow.json", '{"nodes": []}');
    expect(await body()).toEqual({ file: { nodes: [] }, name: "My flow" });
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    apiFetch.mockClear();
    pick("my-flow.json", '{"name": "Triage"}');
    expect(await body()).toEqual({ file: { name: "Triage" }, name: undefined });
    apiFetch.mockClear();
    pick("agent.py", "from agents import Agent");
    expect(await body()).toEqual({ code: "from agents import Agent", name: "Agent" });
  });

  it("says which file is not JSON, and asks the server nothing", async () => {
    show(<FileImport projectId="p1" onDone={() => undefined} />);
    pick("flow.json", "name: x");
    expect((await screen.findByRole("alert")).textContent).toMatch(/^flow\.json is not a JSON file/);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});

describe("a pack", () => {
  const open = (name = "Ticket triage (v2)") => { show(<PackExport wfId="wf_1" name={name} />); fireEvent.click(screen.getByRole("button", { name: /Share as a pack/ })); };

  it("is downloaded with what was filled in, under the workflow's name", async () => {
    expect(packQuery({ version: " ", author: "", licence: "" })).toBe("");
    open();
    fireEvent.change(screen.getByLabelText("pack author"), { target: { value: " Ada & Co " } });
    fireEvent.click(screen.getByTestId("pack-download"));
    expect(apiDownload).toHaveBeenCalledWith("/workflows/wf_1/pack?version=1.0.0&author=Ada+%26+Co", "ticket-triage-v2-1.0.0.acpack");
    apiDownload.mockRejectedValue(new Error("fix the workflow first"));
    fireEvent.click(screen.getByTestId("pack-download"));
    expect((await screen.findByRole("alert")).textContent).toBe("fix the workflow first");
  });

  it("goes into the organisation's gallery only from an admin", () => {
    as("builder");
    open();
    expect(screen.getByTestId("pack-download")).toBeTruthy();
    expect(screen.queryByTestId("pack-share")).toBeNull();
  });
});

describe("an Agent Spec file", () => {
  it("is saved, and what does not carry over is listed", async () => {
    URL.createObjectURL = vi.fn(() => "blob:x");
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    apiFetch.mockResolvedValue({ spec: { a: 1 }, report: ["Guards are left out"] });
    show(<AgentSpecExport wfId="wf_1" name="Triage" />);
    await act(async () => fireEvent.click(screen.getByRole("button")));
    expect((await screen.findByTestId("agentspec-report")).textContent).toContain("Guards are left out");
    expect(click).toHaveBeenCalledTimes(1);
    click.mockRestore();
  });
});

describe("the contract", () => {
  it("counts what would break for callers of the version compared with", async () => {
    apiFetch.mockImplementation(async (path) => (path.endsWith("/contract")
      ? { input: { text: { type: "string" }, any: {} }, output: {}, pauses: { ask: "approval" } }
      : [{ severity: "breaking", message: "input 'lang' is now required" }, { severity: "compatible", message: "new output" }]));
    show(<ContractSection wfId="wf_1" against="2" />);
    expect((await screen.findByTestId("contract-diff")).textContent).toContain("1 breaking change(s) vs v2");
    const text = screen.getByTestId("contract").textContent!;
    expect(text).toContain("text: string, any: any");
    expect(text).toContain("Output —");
    expect(text).toContain("ask (approval)");
    expect(apiFetch.mock.calls.map(([p]) => p)).toContain("/workflows/wf_1/versions/2/contract-diff/draft");
  });
});
