// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ManifestItemOut } from "../api/generated";
import type { Role } from "../api/session";

const calls: { path: string; json?: Record<string, unknown> }[] = [];
let project: Role = "builder", org: Role = "builder";
let items: ManifestItemOut[] = [];
let refuse: Error | null = null;
const dialogs = { confirmDialog: vi.fn(async () => true), toast: vi.fn() };
const download = vi.fn(async () => undefined), open = vi.fn();
const RANK: Role[] = ["user", "viewer", "reviewer", "builder", "admin"];

vi.mock("../ui/dialog", () => dialogs);
vi.mock("../api/session", () => ({
  useCan: (r: Role) => RANK.indexOf(project) >= RANK.indexOf(r), useCanOrg: (r: Role) => RANK.indexOf(org) >= RANK.indexOf(r),
}));
vi.mock("../api/queries", () => ({ PROJECT_ID: "prj_a", PROJECT_NAME: "Support", switchProject: open }));
vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, public problem: Record<string, unknown>) { super(String(problem.detail)); }
  }
  return {
    ApiError, apiDownload: download,
    apiFetch: vi.fn(async (path: string, init?: { json?: Record<string, unknown> }) => {
      calls.push({ path, json: init?.json });
      const plan = { plan_hash: `h${calls.length}`, prune: false, items, summary: {}, warnings: ["notes.txt: left alone"] };
      if (path === "/projects/import/plan") return { ...plan, name: "Support" };
      if (path.endsWith("/plan")) return plan;
      if (refuse) { const e = refuse; refuse = null; throw e; }
      const out = { plan_hash: "h", applied: items.filter((i) => !i.skipped), skipped: items.filter((i) => i.skipped) };
      return path === "/projects/import" ? { ...out, project_id: "prj_new", name: init?.json?.name } : out;
    }),
  };
});

const { ApiError } = await import("../api/client");
const { MAX_ZIP_BYTES, ProjectFiles, shown } = await import("./ProjectFiles");
const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProjectFiles /></QueryClientProvider>);
const zip = new File(["PK zip"], "support.zip", { type: "application/zip" });
const choose = (file = zip) => fireEvent.change(screen.getByTestId("project-files-input"), { target: { files: [file] } });
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const to = (end: string) => calls.filter((c) => c.path.endsWith(end));

const variable: ManifestItemOut = { kind: "variable", name: "CRM_URL", action: "update", diff: [{ path: "value", before: "a" as never, after: "b" as never }] };
const secret: ManifestItemOut = { kind: "secret", name: "CRM_TOKEN", action: "create", skipped: "needs secret" };
const same: ManifestItemOut = { kind: "workflow", name: "greeter", action: "none" };
const gone: ManifestItemOut = { kind: "trigger", name: "greeter/cron", action: "delete" };

beforeEach(() => { calls.length = 0; project = org = "builder"; items = [variable, secret, same]; refuse = null; vi.clearAllMocks(); });
afterEach(cleanup);

describe("a project as files (LAST-D)", () => {
  it("downloads for everyone, and imports for builders only", () => {
    project = org = "viewer";
    show();
    fireEvent.click(button("Download the files"));
    expect(screen.queryByTestId("project-files-input")).toBeNull();
    expect(screen.getByText("Importing files needs the Builder role.")).toBeTruthy();
    return waitFor(() => expect(download).toHaveBeenCalledWith("/projects/prj_a/manifest", expect.any(String)));
  });

  it("says what the files leave out, and names tables and the default model in words", async () => {
    items = [{ kind: "table", name: "Leads", action: "create" }, { kind: "default_model", name: "project", action: "create" }];
    show();
    expect(screen.getByText(/^Not in the files: .*the rows of tables/)).toBeTruthy();
    choose();
    expect(await screen.findByText("Leads")).toBeTruthy();
    expect(screen.getByTestId("project-files-plan").textContent).toContain("default model");
    expect(screen.getByTestId("project-files-plan").textContent).not.toContain("default_model");
  });

  it("shows what would change before anything does, then does exactly that plan", async () => {
    show();
    choose();
    expect(await screen.findByText("1 change to this project")).toBeTruthy();
    expect(screen.getByText("CRM_URL")).toBeTruthy();
    expect(screen.getByText(/needs secret/)).toBeTruthy();
    expect(screen.queryByText("greeter")).toBeNull(); // unchanged: not listed
    expect(screen.getByText("notes.txt: left alone")).toBeTruthy();
    expect(calls.map((c) => c.path)).toEqual(["/projects/prj_a/manifest/plan"]);
    fireEvent.click(button("Import these changes"));
    await screen.findByTestId("project-files-done");
    expect(to("/apply")[0].json).toEqual({ archive: btoa("PK zip"), prune: false, plan_hash: "h1" });
    expect(dialogs.confirmDialog).not.toHaveBeenCalled();
    expect(screen.getByText("CRM_TOKEN")).toBeTruthy(); // left for the person to do
  });

  it("asks before it deletes, and does nothing on no", async () => {
    show();
    choose();
    await screen.findByText("1 change to this project");
    items = [variable, gone];
    fireEvent.click(screen.getByRole("checkbox"));
    await screen.findByText("2 changes to this project");
    expect(to("/plan")[1].json?.prune).toBe(true);
    dialogs.confirmDialog.mockResolvedValueOnce(false);
    fireEvent.click(button("Import these changes"));
    await waitFor(() => expect(dialogs.confirmDialog).toHaveBeenCalledOnce());
    expect(to("/apply")).toEqual([]);
    fireEvent.click(button("Import these changes"));
    await waitFor(() => expect(to("/apply")).toHaveLength(1));
  });

  it("shows the new plan when the project changed meanwhile", async () => {
    show();
    choose();
    await screen.findByText("1 change to this project");
    refuse = new ApiError(409, { detail: "changed", plan_hash: "x" });
    items = [variable, gone];
    fireEvent.click(button("Import these changes"));
    expect(await screen.findByText(/changed since this list was made/)).toBeTruthy();
    expect(await screen.findByText("2 changes to this project")).toBeTruthy();
    fireEvent.click(button("Import these changes"));
    await screen.findByTestId("project-files-done");
    expect(to("/apply").map((c) => c.json?.plan_hash)).toEqual(["h1", "h3"]);
  });

  it("makes a new project, under another name, and opens it", async () => {
    show();
    choose();
    await screen.findByText("1 change to this project");
    fireEvent.click(screen.getByRole("radio", { name: "As a new project" }));
    expect(await screen.findByText("The new project will hold 1 item")).toBeTruthy();
    const name = screen.getByLabelText<HTMLInputElement>("Name of the new project");
    expect(name.value).toBe("Support");
    fireEvent.change(name, { target: { value: " Support 2 " } });
    fireEvent.click(button("Make the project"));
    fireEvent.click(await screen.findByRole("button", { name: "Open the project" }));
    expect(to("/projects/import")[0].json).toEqual({ archive: btoa("PK zip"), name: "Support 2" });
    expect(open).toHaveBeenCalledWith("prj_new");
  });

  it("offers a project's builder this project only, and the organisation's a new one", async () => {
    org = "viewer";
    show();
    choose();
    await screen.findByText("1 change to this project");
    expect(screen.getAllByRole("radio")).toHaveLength(1);
    cleanup();
    [project, org] = ["viewer", "builder"];
    show();
    choose();
    expect(await screen.findByText("The new project will hold 1 item")).toBeTruthy();
    expect(screen.getAllByRole("radio")).toHaveLength(1);
  });

  it("refuses a file the server would not take", async () => {
    show();
    const big = new File(["x"], "big.zip");
    Object.defineProperty(big, "size", { value: MAX_ZIP_BYTES + 1 });
    choose(big);
    expect((await screen.findByRole("alert")).textContent).toContain("big.zip is larger than 14 MB");
    expect(calls).toEqual([]);
  });

  it("keeps a long value short", () => {
    expect(shown({ a: 1 })).toBe('{"a":1}');
    expect(shown(null)).toBe("–");
    expect(shown("x".repeat(500))).toHaveLength(201);
  });
});
