// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const last = { at: "2026-12-24T09:00:00Z", added: 3, updated: 0, removed: 1, unchanged: 2, skipped: 1, more: false, error: null,
  failed: [{ name: "archive.zip", error: "larger than 20 MB: not fetched" }] };
const sources = [{ id: "s1", kb_id: "kb1", connector: "google_drive", name: "Team", config: { folder_id: "top" }, every_hours: 24,
  documents: 5, running: false, last, synced_at: "2026-12-24T09:00:00Z", created_at: "", mirror_permissions: false,
  service_access: "everyone" }];
const SITE = "contoso.sharepoint.com,2c712604-1370-44e7-a1f5-426573fda80a,2d2244c3-251a-49ea-93a8-39e1c3a060fe";
const apiFetch = vi.fn(async (path: string, init?: { method?: string }): Promise<unknown> => {
  if (path === "/knowledge/kb1/sources" && !init?.method) return sources;
  if (path.startsWith("/connectors/google_drive/browse")) return path.includes("path=f1") ? [] : [{ id: "f1", name: "Policies" }];
  if (path.startsWith("/connectors/sharepoint/browse")) {
    const where = decodeURIComponent(path.split("path=")[1] ?? "");
    if (!where) return [{ id: SITE, name: "HR" }];
    if (where === SITE) return [{ id: "b!lib", name: "Documents" }];
    return where === "b!lib" ? [{ id: "b!lib~01POL", name: "Policies" }] : [];
  }
  if (path === "/connectors/confluence/browse") return [{ id: "98306", name: "People Team" }, { id: "98307", name: "Engineering" }];
  if (path.endsWith("/secrets")) return [{ name: "S3_KEY" }, { name: "S3_SECRET" }];
  if (path.endsWith("/sync")) return last;
  return { id: "s9" };
});
let admin = true;
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch, SLOW_REQUEST_TIMEOUT_MS: 600_000 }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => admin, useCan: () => true, useCanOrg: () => admin, ME: { role: "builder" } }));
vi.mock("../ui/dialog", () => ({ confirmDialog: async () => true }));
vi.mock("../api/queries", async () => {
  const { useQuery } = await import("@tanstack/react-query");
  return { PROJECT_ID: "p1", useSecretNames: () => useQuery({ queryKey: ["secrets"], queryFn: () => apiFetch("/projects/p1/secrets") }) };
});

const { Sources } = await import("./Sources");

afterEach(() => { cleanup(); apiFetch.mockClear(); admin = true; });

function renderSources(builder = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><Sources kbId="kb1" builder={builder} onChange={() => undefined} /></MemoryRouter></QueryClientProvider>);
}

describe("Knowledge sources (COMP-6)", () => {
  it("lets an admin mirror an app's permissions, then syncs to read them (COMP-8)", async () => {
    renderSources();
    const who = await screen.findByLabelText("who finds Team");
    expect((who as HTMLSelectElement).value).toBe("open");
    fireEvent.change(who, { target: { value: "mirror" } });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s1",
      { method: "PATCH", json: { mirror_permissions: true, service_access: "everyone" } }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s1/sync", { method: "POST", timeoutMs: 600_000 }));
  });

  it("shows a builder who finds a source's files without letting them change it", async () => {
    admin = false;
    renderSources();
    await screen.findByTestId("kb-source");
    expect(screen.queryByLabelText("who finds Team")).toBeNull();
    expect(screen.getByText("Every run")).toBeTruthy();
  });

  it("lists a source with its last sync, changes its schedule, syncs it and removes it", async () => {
    renderSources();
    expect((await screen.findByTestId("kb-source-last")).textContent).toBe("3 added, 1 removed, 2 unchanged, 1 skipped (not a type it reads); 1 file failed");
    fireEvent.change(screen.getByLabelText("sync Team"), { target: { value: "" } });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s1", { method: "PATCH", json: { every_hours: null } }));
    fireEvent.click(screen.getByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s1/sync", { method: "POST", timeoutMs: 600_000 }));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "remove source Team" })); });
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s1", { method: "DELETE" }));
  });

  it("lets an admin browse the service connection's folders and follow one, then syncs it", async () => {
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a Google Drive folder…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Policies" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/connectors/google_drive/browse?path=f1"));
    fireEvent.click(await screen.findByRole("button", { name: "Follow Policies" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources",
      { method: "POST", json: { connector: "google_drive", name: "Policies", config: { folder_id: "f1" } } }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources/s9/sync", { method: "POST", timeoutMs: 600_000 }));
  });

  it("tells a builder an admin adds a Drive folder, and never browses for them", async () => {
    admin = false;
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a Google Drive folder…" }));
    expect(screen.getByRole("status").textContent).toContain("an admin adds it");
    expect(apiFetch.mock.calls.some(([p]) => String(p).includes("/browse"))).toBe(false);
  });

  it("adds an S3 bucket whose keys are two of the project's secrets", async () => {
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add an S3 bucket…" }));
    fireEvent.change(screen.getByLabelText("bucket"), { target: { value: "docs-bucket" } });
    fireEvent.change(screen.getByLabelText("prefix"), { target: { value: "handbook/" } });
    await screen.findAllByRole("option", { name: "S3_KEY" });
    fireEvent.change(screen.getByLabelText("access key id secret"), { target: { value: "S3_KEY" } });
    fireEvent.change(screen.getByLabelText("secret access key secret"), { target: { value: "S3_SECRET" } });
    fireEvent.click(screen.getByRole("button", { name: "Follow the bucket" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources", { method: "POST", json: {
      connector: "s3", config: { bucket: "docs-bucket", region: "us-east-1", prefix: "handbook/", path_style: false,
        access_key_id: { $secret: "S3_KEY" }, secret_access_key: { $secret: "S3_SECRET" } } } }));
  });

  it("lets an admin pick a SharePoint site, then a library, then a folder in it, and follows it (COMP-7)", async () => {
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a SharePoint library…" }));
    fireEvent.click(await screen.findByRole("button", { name: "HR" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith(`/connectors/sharepoint/browse?path=${encodeURIComponent(SITE)}`));
    expect(screen.getByRole("button", { name: "Open a library to follow it" }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(await screen.findByRole("button", { name: "Documents" }));
    expect((await screen.findByRole("button", { name: "Follow Documents" })).hasAttribute("disabled")).toBe(false);
    fireEvent.click(await screen.findByRole("button", { name: "Policies" }));
    fireEvent.click(await screen.findByRole("button", { name: "Follow Documents › Policies" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources", { method: "POST",
      json: { connector: "sharepoint", name: "Documents › Policies", config: { drive_id: "b!lib", folder_id: "01POL" } } }));
  });

  it("follows a pasted library id, and tells a builder an admin adds a library", async () => {
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a SharePoint library…" }));
    fireEvent.change(screen.getByLabelText("library id"), { target: { value: "b!pasted" } });
    fireEvent.click(screen.getByRole("button", { name: "Follow b!pasted" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources",
      { method: "POST", json: { connector: "sharepoint", name: "b!pasted", config: { drive_id: "b!pasted" } } }));
    cleanup();
    apiFetch.mockClear();
    admin = false;
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a SharePoint library…" }));
    expect(screen.getByRole("status").textContent).toContain("an admin adds it");
    expect(apiFetch.mock.calls.some(([p]) => String(p).includes("/browse"))).toBe(false);
  });

  it("lets an admin pick a Confluence space and follow it (COMP-9), and tells a builder an admin adds one", async () => {
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a Confluence space…" }));
    expect((screen.getByRole("button", { name: "Pick a space" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(await screen.findByRole("button", { name: "People Team" }));
    fireEvent.click(screen.getByRole("button", { name: "Follow People Team" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/knowledge/kb1/sources",
      { method: "POST", json: { connector: "confluence", name: "People Team", config: { space_id: "98306" } } }));
    cleanup(); apiFetch.mockClear(); admin = false;
    renderSources();
    fireEvent.click(await screen.findByRole("button", { name: "Add a Confluence space…" }));
    expect(screen.getByRole("status").textContent).toContain("an admin adds it");
    expect(apiFetch.mock.calls.some(([p]) => String(p).startsWith("/connectors/confluence"))).toBe(false);
  });

  it("shows nothing to a viewer when the knowledge base follows no source", async () => {
    sources.length = 0;
    renderSources(false);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect(screen.queryByTestId("kb-sources")).toBeNull();
  });
});
