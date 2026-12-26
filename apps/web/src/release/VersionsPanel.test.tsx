// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { triage } from "../test/fixtures";

let failDiff = false;
let nodes: unknown = { changed: [], added: [], removed: [] };
let releaseRestore: (() => void) | null = null;
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  ApiError: class extends Error {},
  apiDownload: vi.fn(),
  apiFetch: vi.fn(async (path: string, init?: { method?: string }) => {
    if (path.endsWith("/versions") && init?.method === "POST") return { id: "v2", semver: "1.1.0", created_at: "2026-12-23T10:00:00Z" };
    if (path.endsWith("/versions")) return [{ id: "v1", semver: "1.0.0", created_at: "2026-12-22T10:00:00Z", message: "first" }];
    if (path.includes("/diff/draft")) {
      if (failDiff) throw new Error("the server said no");
      return { summary: "1 step changed", nodes, resources: {} };
    }
    if (path.endsWith("/restore")) { await new Promise<void>((r) => (releaseRestore = r)); return {}; }
    return new Promise(() => undefined); // the reload after a restore: not needed here
  }),
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("./ContractSection", () => ({ ContractSection: () => null }));
const toast = vi.fn();
vi.mock("../ui/dialog", () => ({ confirmDialog: vi.fn(async () => true), toast: (...a: unknown[]) => toast(...a) }));

const { useEditor } = await import("../editor/store");
const { VersionsPanel } = await import("./VersionsPanel");
const { SaveEdit } = await import("../run/Timeline");

const withQueries = (ui: ReactNode) =>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>;

beforeEach(() => {
  failDiff = false;
  toast.mockClear();
  useEditor.setState({ wf: triage(), workflowId: "wf_1", version: 3, pending: [], inflight: false, load: vi.fn(async () => undefined) });
});
afterEach(cleanup);

describe("versions say what they did", () => {
  it("says a version was saved", async () => {
    render(withQueries(<VersionsPanel />));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save version" })); });
    expect(toast).toHaveBeenCalledWith("Saved version 1.1.0.");
  });

  it("shows a failed comparison instead of nothing", async () => {
    failDiff = true;
    render(withQueries(<VersionsPanel />));
    const compare = await screen.findByRole("button", { name: "Compare" });
    await act(async () => { fireEvent.click(compare); });
    expect((await screen.findByRole("alert")).textContent).toBe("Could not compare v1.0.0: the server said no");
    expect((screen.getByRole("button", { name: "Compare" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows what a setting was and is, and the steps added", async () => {
    const added = triage().nodes[0];
    nodes = { changed: [{ id: "n9", name: "Reply", fields: [{ path: "config.prompt", before: "Be brief", after: "Be kind" }, { path: "config.tone", before: null, after: 2 }] }], added: [added.id], removed: ["n_old"] };
    render(withQueries(<VersionsPanel />));
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Compare" })); });
    expect(await screen.findByText("Be brief")).toBeTruthy();
    expect(screen.getByText("Be kind").closest("li")!.textContent).toBe("config.prompt: Be brief → Be kind");
    expect(screen.getByText("(empty)").closest("li")!.textContent).toBe("config.tone: (empty) → 2");
    expect(screen.getByText(added.name ?? added.id).closest("li")!.textContent).toContain("added");
    nodes = { changed: [], added: [], removed: [] };
  });

  it("is busy while it restores, then says so", async () => {
    render(withQueries(<VersionsPanel />));
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Restore" })); });
    expect((screen.getByRole("button", { name: "Restoring…" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Compare" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => { releaseRestore!(); });
    expect(toast).toHaveBeenCalledWith("Restored v1.0.0 as the draft.");
    expect(screen.getByRole("button", { name: "Restore" })).toBeTruthy();
  });
});

describe("a checkpoint's Save edit", () => {
  it("is busy while it saves, then says it saved", async () => {
    let done!: () => void;
    render(<SaveEdit disabled={false} onSave={() => new Promise<void>((r) => (done = r))} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save edit" })); });
    expect((screen.getByRole("button", { name: "Saving…" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => { done(); });
    expect(toast).toHaveBeenCalledWith("Saved the edit to this checkpoint.");
  });

  it("says why an edit was not saved", async () => {
    render(<SaveEdit disabled={false} onSave={async () => { throw new Error("checkpoint not found"); }} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save edit" })); });
    expect(screen.getByRole("alert").textContent).toBe("Not saved: checkpoint not found");
  });
});
