// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BatchOut, BatchPreview } from "../api/generated";
import { chosen, kindOf, progress, resultsName } from "./batches";

const preview: BatchPreview = { columns: ["Name", "notes"], fields: ["who", "topic"], mapping: { who: "Name" }, rows: 3, sample: [] };
const running: BatchOut = {
  id: "bat_1", app_id: "dep_1", title: "Greeter", name: "people.csv", status: "running", total: 3, concurrency: 2,
  counts: { success: 1, running: 1, queued: 1 }, created_at: "2026-12-24T10:00:00Z", started_by: "usr_1",
  note: "Waiting: you reached your runs for today.",
};
const posts: { url: string; body: FormData; headers: Headers }[] = [];
let batches: BatchOut[] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string) => (path.endsWith("/batches") ? { items: batches, next_cursor: null } : { items: [] })),
  apiDownload: vi.fn(),
  failed: vi.fn(async (res: Response) => new Error(`HTTP ${res.status}`)),
  authFetch: vi.fn(async (url: string, init: RequestInit) => {
    posts.push({ url, body: init.body as FormData, headers: new Headers(init.headers) });
    const body = url.endsWith("/preview") ? preview : running;
    return new Response(JSON.stringify(body), { status: url.endsWith("/preview") ? 200 : 201, headers: { "content-type": "application/json" } });
  }),
}));

const { BulkRuns } = await import("./BulkRuns");
const { DialogHost } = await import("../ui/dialog");
const { apiDownload, apiFetch } = await import("../api/client");

afterEach(() => { cleanup(); posts.length = 0; batches = []; });

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter><BulkRuns appId="dep_1" onOpen={() => {}} /><DialogHost /></MemoryRouter></QueryClientProvider>);
}

describe("bulk runs", () => {
  it("counts rows that ended or wait as done and says what is left", () => {
    const p = progress({ total: 5, status: "running", counts: { success: 2, error: 1, waiting: 1, queued: 1 } });
    expect(p.done).toBe(4);
    expect(p.label).toBe("2 done · 1 waiting for approval · 1 failed · 1 to go (of 5)");
    expect(progress({ total: 2, status: "running", counts: {} }).label).toBe("nothing yet (of 2)");
  });

  it("names the results after the file and drops fields left empty", () => {
    expect(resultsName("people.csv")).toBe("people results.csv");
    expect(resultsName(".csv")).toBe("rows results.csv");
    expect(resultsName("people.xlsx", kindOf("people.xlsx"))).toBe("people results.xlsx");
    expect(chosen({ who: "Name", topic: "" })).toEqual({ who: "Name" });
  });

  it("previews a file, lets the person map a column and starts it once with an idempotency key", async () => {
    show();
    const file = new File(["Name,notes\nAda,x\n"], "people.csv", { type: "text/csv" });
    fireEvent.change(screen.getByTestId("bulk-file"), { target: { files: [file] } });
    await screen.findByTestId("bulk-mapping");
    expect(screen.getByText(/3 rows in/).textContent).toContain("people.csv");
    expect((screen.getByLabelText("who") as HTMLSelectElement).value).toBe("Name");  // suggested by the server
    fireEvent.change(screen.getByLabelText("topic"), { target: { value: "notes" } });
    fireEvent.click(screen.getByTestId("bulk-start"));
    await waitFor(() => expect(posts).toHaveLength(2));
    const start = posts[1];
    expect(start.url).toBe("/api/v1/apps/dep_1/batches");
    expect(JSON.parse(start.body.get("mapping") as string)).toEqual({ who: "Name", topic: "notes" });
    expect(start.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    await waitFor(() => expect(screen.queryByTestId("bulk-mapping")).toBeNull());
  });

  it("reads another sheet of a workbook, and starts the one shown", async () => {
    show();
    Object.assign(preview, { sheets: ["People", "Leads"], sheet: "People" });
    try {
      const file = new File(["PK"], "people.xlsx");
      fireEvent.change(screen.getByTestId("bulk-file"), { target: { files: [file] } });
      const sheet = (await screen.findByLabelText("Sheet")) as HTMLSelectElement;
      expect(sheet.value).toBe("People");
      expect(posts[0].body.get("sheet")).toBeNull(); // its first, as the server says
      Object.assign(preview, { sheet: "Leads" });
      fireEvent.change(sheet, { target: { value: "Leads" } });
      await waitFor(() => expect(posts).toHaveLength(2));
      expect(posts[1].body.get("sheet")).toBe("Leads");
      await waitFor(() => expect((screen.getByLabelText("Sheet") as HTMLSelectElement).value).toBe("Leads"));
      fireEvent.click(screen.getByTestId("bulk-start"));
      await waitFor(() => expect(posts).toHaveLength(3));
      expect(posts[2].body.get("sheet")).toBe("Leads");
    } finally { Object.assign(preview, { sheets: undefined, sheet: undefined }); }
  });

  it("gives the results back as the file came, or as the other kind", async () => {
    batches = [{ ...running, name: "people.xlsx" }];
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Download results" }));
    fireEvent.click(screen.getByRole("button", { name: "as CSV" }));
    await waitFor(() => expect(vi.mocked(apiDownload).mock.calls).toEqual([
      ["/apps/dep_1/batches/bat_1/results?format=xlsx", "people results.xlsx"], ["/apps/dep_1/batches/bat_1/results?format=csv", "people results.csv"],
    ]));
  });

  it("links the rows waiting for approval to the Inbox, for those who may open it", async () => {
    batches = [{ ...running, counts: { success: 1, waiting: 2 } }];
    show();
    const link = await screen.findByRole("link", { name: "Decide the 2 waiting rows in the Inbox" });
    expect(link.getAttribute("href")).toBe("/inbox?batch=bat_1");
    cleanup();
    const { useMe } = await import("../api/session");
    const before = useMe.getState();
    useMe.setState({ me: { ...before.me, role: "user", project_role: "user" } as typeof before.me });
    try {
      show();
      expect((await screen.findByTestId("bulk-waiting")).textContent).toBe("2 rows wait for approval in the Inbox.");
      expect(screen.queryByRole("link")).toBeNull();
    } finally { useMe.setState(before); }
  });

  it("retries failed rows, and asks first when some had started", async () => {
    const sent = () => vi.mocked(apiFetch).mock.calls.filter(([url]) => String(url).endsWith("/retry")).map(([url, o]) => [url, o?.json]);
    batches = [{ ...running, status: "done", note: null, counts: { success: 1, error: 2 }, never_started: 1 }];
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Retry 2 failed rows" }));
    const asked = await screen.findByTestId("dialog");
    expect(asked.textContent).toContain("1 row failed after starting.");
    expect(asked.textContent).toContain("1 row never started");
    expect(sent()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Run them again" }));
    await waitFor(() => expect(sent()).toEqual([["/apps/dep_1/batches/bat_1/retry", { repeat_started: true }]]));
    fireEvent.click(screen.getByRole("button", { name: "Only the 1 row that never started" }));
    await waitFor(() => expect(sent()[1]).toEqual(["/apps/dep_1/batches/bat_1/retry", { repeat_started: false }]));
  });

  it("offers no retry while rows are still running", async () => {
    batches = [{ ...running, counts: { running: 1, error: 2 }, never_started: 2 }];
    show();
    await screen.findByTestId("bulk-bat_1");
    expect(screen.queryByRole("button", { name: /Retry/ })).toBeNull();
  });

  it("lists the person's bulk runs with their progress, why they wait and a way to stop them", async () => {
    batches = [running];
    show();
    const item = await screen.findByTestId("bulk-bat_1");
    expect(item.textContent).toContain("people.csv");
    expect(item.textContent).toContain("1 done · 1 running · 1 to go (of 3)");
    expect(item.textContent).toContain("you reached your runs for today");
    expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download results" })).toBeTruthy();
  });
});
