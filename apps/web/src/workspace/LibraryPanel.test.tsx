// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: unknown };
const apiFetch = vi.fn<(path: string, init?: Init) => Promise<unknown>>();
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: (p: string, i?: Init) => apiFetch(p, i) }));

const { LibraryPanel, PublishToLibrary, publishable } = await import("./LibraryPanel");
const { DialogHost } = await import("../ui/dialog");
const { useMe } = await import("../api/session");

const versions = [
  { tag: "v2", message: "angle brackets", created_at: "2026-12-24T00:00:00Z", blocks: [] },
  { tag: "v1", message: "first", created_at: "2026-12-23T00:00:00Z", blocks: [] },
];
let pinned: Record<string, unknown>;
beforeEach(() => {
  pinned = {
    tag: "v1", latest: "v2", update_available: true, available: true, modified: false,
    blocks: [{ kind: "tool", name: "lookup" }], missing_requirements: ["rapidfuzz==3.9.0"],
  };
  apiFetch.mockReset();
  apiFetch.mockImplementation(async (path, init) => {
    if (path.startsWith("/org/library")) return { items: versions, next_cursor: null };
    if (path.endsWith("/library") && init?.method === "PUT") {
      pinned = { ...pinned, tag: (init.json as { tag: string }).tag, update_available: false };
      return pinned;
    }
    if (path.endsWith("/library")) return pinned;
    if (path.endsWith("/library/versions")) return { tag: (init!.json as { tag: string }).tag };
    throw new Error(`unexpected ${path}`);
  });
});
afterEach(() => { cleanup(); useMe.setState((s) => ({ me: { ...s.me, role: "admin" } })); });

function show(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}<DialogHost /></QueryClientProvider>);
}

describe("the organisation library panel (DEV-9b)", () => {
  it("says which version is pinned, what is newer and which packages the code needs", async () => {
    show(<LibraryPanel />);
    const panel = await screen.findByTestId("library-panel");
    await waitFor(() => expect(panel.textContent).toContain("v1 pinned"));
    expect(screen.getByTestId("library-update").textContent).toContain("A newer version is out: v2");
    expect(screen.getByTestId("library-requirements").textContent).toContain("rapidfuzz==3.9.0");
    expect(panel.textContent).toContain("lookup: in the palette under Organisation library");
  });

  it("pins another version after asking", async () => {
    show(<LibraryPanel />);
    const select = await screen.findByTestId("library-version");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    fireEvent.change(select, { target: { value: "v2" } });
    fireEvent.click(screen.getByRole("button", { name: "Pin" }));
    const ask = await screen.findByRole("dialog", { name: /Pin the organisation library's v2/ });
    expect(ask.textContent).toContain("angle brackets");
    fireEvent.click(within(ask).getByRole("button", { name: "Pin" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/library", { method: "PUT", json: { tag: "v2" } }));
  });

  it("shows a viewer the pinned version without buttons that would be refused", async () => {
    useMe.setState((s) => ({ me: { ...s.me, role: "viewer" } }));
    show(<LibraryPanel />);
    await waitFor(() => expect(screen.getByTestId("library-panel").textContent).toContain("A newer version is out: v2."));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/org/library?limit=50", undefined));
    expect(within(screen.getByTestId("library-panel")).queryAllByRole("button")).toEqual([]);
    expect(screen.queryByTestId("library-version")).toBeNull();
  });

  it("publishes a file as a new version on top of the newest one", async () => {
    show(<PublishToLibrary path="flows/wf_a/tools/crm.py" />);
    fireEvent.click(screen.getByTestId("publish-to-library"));
    const tag = await screen.findByRole("dialog", { name: "Publish to the organisation library" });
    fireEvent.change(within(tag).getByLabelText("Version tag"), { target: { value: " v3 " } });
    fireEvent.click(within(tag).getByRole("button", { name: "Publish" }));
    const message = await screen.findByRole("dialog", { name: /What changed in v3/ });
    fireEvent.change(within(message).getByLabelText("Message (optional)"), { target: { value: "CRM lookup" } });
    fireEvent.click(within(message).getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/projects/prj_default/library/versions", {
      method: "POST", json: { tag: "v3", message: "CRM lookup", paths: ["flows/wf_a/tools/crm.py"], base: "latest" },
    }));
  });

  it("offers publishing for code files of the project only", () => {
    expect(publishable("tools/crm.py") && publishable("flows/wf_a/scripts/x.mjs") && publishable("nodes/n.py")).toBe(true);
    expect(publishable("org/tools/crm.py") || publishable("events/on.py") || publishable("tools/__init__.py")
      || publishable("README.md")).toBe(false);
  });
});
