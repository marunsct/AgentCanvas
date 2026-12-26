// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const NEEDS = { models: [], tools: [], connectors: [], knowledge: [], approvals: 0, secrets: ["CRM_KEY"], actions: [], connections: [], apps: [], setup: [] };
const entry = (id: string, source: "organisation" | "included" | "public", extra: object = {}) => ({
  id, source, name: id === "gal_1" ? "Lead scoring" : "Hello", version: "1.0.0", description: "", author: "Ada", licence: "MIT",
  category: "Sales", tags: ["crm"], needs: NEEDS, code: [], size: 10, sha256: "a".repeat(64), ...extra,
});
const PREVIEW = {
  name: "Lead scoring", version: "1.0.0", author: "Ada", licence: "MIT", description: "Scores leads", category: "Sales", tags: [],
  readme: "", sha256: "b".repeat(64), size: 100, needs: NEEDS, steps: [], kit: ["a dataset of 4 examples"],
  code: ["workspace/nodes/lead_scoring.py"], left_out: ["a webhook trigger"], has_screenshot: false,
  files: [
    { path: "nodes/lead_scoring.py", size: 20, code: true, exists: true, content: "def score(state): ..." },
    { path: "flows/{{workflow_key}}/data.json", size: 2, code: false, exists: false, content: null },
  ],
};
const calls: [string, { method?: string; json?: unknown } | undefined][] = [];
let admin = true;
let gallery: unknown = { items: [entry("gal_1", "organisation"), entry("public:hello", "public")], public: "gallery.example.com", public_error: null };
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    calls.push([path, init]);
    if (path === "/gallery") return gallery;
    if (path.endsWith("/packs/inspect")) return PREVIEW;
    if (path.endsWith("/packs/import")) return { id: "wf_new", name: "Lead scoring", report: ["Set the secret CRM_KEY in Settings > Secrets."] };
    return {};
  }),
}));
vi.mock("../api/session", () => ({ useCanOrg: () => admin, useCan: () => true, can: () => true, canOrg: () => admin }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));

const { PackGallery, filterEntries, toBase64 } = await import("./PackGallery");
const { packQuery } = await import("../release/PackExport");

afterEach(() => { cleanup(); calls.length = 0; admin = true; });

const wrap = (node: ReactNode) =>
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider></MemoryRouter>);

describe("packs and the gallery (COMP-10)", () => {
  it("lists the organisation's packs, then the public gallery's", async () => {
    wrap(<PackGallery projectId="prj_1" />);
    expect((await screen.findByTestId("gallery-gal_1")).textContent).toContain("Your organisation");
    expect(screen.getByTestId("gallery-public:hello").textContent).toContain("Public gallery");
    expect(screen.getByText("Remove")).toBeTruthy(); // admins remove the organisation's own; never a public one
    expect(screen.getAllByText("Remove")).toHaveLength(1);
  });

  it("says that no pack matches a search, not that there are none", async () => {
    wrap(<PackGallery projectId="prj_1" />);
    await screen.findByTestId("gallery-gal_1");
    fireEvent.change(screen.getByLabelText("search the gallery"), { target: { value: "zzz" } });
    expect(screen.getByTestId("gallery-no-match").textContent).toContain("No pack matches “zzz”.");
    expect(screen.queryByTestId("gallery-own-empty")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all packs" }));
    expect(screen.getByTestId("gallery-gal_1")).toBeTruthy();
  });

  it("shows the packs that come with the server, and no public gallery when none is named", async () => {
    const before = gallery;
    gallery = { items: [entry("included:hello", "included")], public: null, public_error: null };
    wrap(<PackGallery projectId="prj_1" />);
    expect((await screen.findByTestId("gallery-included")).textContent).toContain("Comes with AgentCanvas");
    expect(screen.getByTestId("gallery-own-empty")).toBeTruthy();
    expect(screen.queryByText("Remove")).toBeNull();
    expect(screen.queryByText(/Public gallery/)).toBeNull();
    fireEvent.click(screen.getByTestId("gallery-open-included:hello"));
    await waitFor(() => expect(calls.find(([p]) => p.endsWith("/packs/inspect"))?.[1]?.json).toEqual({ gallery_id: "included:hello" }));
    gallery = before;
  });

  it("says why the public gallery is not shown, and keeps the organisation's", async () => {
    gallery = { items: [entry("gal_1", "organisation")], public: "gallery.example.com", public_error: "the gallery index answered 500" };
    admin = false;
    wrap(<PackGallery projectId="prj_1" />);
    expect((await screen.findByTestId("gallery-public-error")).textContent).toContain("500");
    expect(screen.getByTestId("gallery-gal_1")).toBeTruthy();
    expect(screen.queryByText("Remove")).toBeNull();
    gallery = { items: [entry("gal_1", "organisation"), entry("public:hello", "public")], public: "gallery.example.com", public_error: null };
  });

  it("imports only after its code was read and accepted, the reviewed pack exactly", async () => {
    wrap(<PackGallery projectId="prj_1" />);
    fireEvent.click(await screen.findByTestId("gallery-open-gal_1"));
    await screen.findByTestId("pack-code");
    expect(calls.find(([p]) => p === "/projects/prj_1/packs/inspect")?.[1]?.json).toEqual({ gallery_id: "gal_1" });
    expect(screen.getByTestId("pack-kept").textContent).toContain("nodes/lead_scoring.py");
    expect(screen.getByText("def score(state): ...")).toBeTruthy();
    const go = screen.getByTestId("pack-import") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.click(screen.getByTestId("pack-accept-code"));
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(calls.some(([p]) => p === "/projects/prj_1/packs/import")).toBe(true));
    expect(calls.find(([p]) => p === "/projects/prj_1/packs/import")?.[1]?.json)
      .toEqual({ gallery_id: "gal_1", accept_code: true, sha256: PREVIEW.sha256 });
  });

  it("searches, encodes files and builds the download address", () => {
    const items = [entry("gal_1", "organisation"), entry("public:hello", "public", { tags: ["greeting"] })] as never[];
    expect(filterEntries(items, "greet").map((i: { id: string }) => i.id)).toEqual(["public:hello"]);
    expect(filterEntries(items, " ")).toHaveLength(2);
    expect(toBase64(new TextEncoder().encode("PK\u0003\u0004"))).toBe(btoa("PK\u0003\u0004"));
    const big = new Uint8Array(100_000).fill(65);
    expect(toBase64(big)).toBe(btoa("A".repeat(100_000)));
    expect(packQuery({ version: "2.0.0", author: " Ada ", licence: "" })).toBe("?version=2.0.0&author=Ada");
    expect(packQuery({ version: "", author: "", licence: "" })).toBe("");
  });
});
