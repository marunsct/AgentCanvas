// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DialogHost } from "../ui/dialog";

const posts: [string, unknown][] = [];
let frameworks: { id: string; label: string }[] = [];
let experiments: unknown[] = [];
let refuse = ""; // the path the API refuses to change

vi.mock("../api/client", () => ({
  ApiError: class extends Error {},
  apiDownload: vi.fn(),
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method && refuse && path.endsWith(refuse)) throw new Error(`refused: ${refuse}`);
    if (init?.method === "POST") {
      posts.push([path, init.json]);
      return { id: `new_${posts.length}` };
    }
    if (path === "/workflows/wf1") return { name: "Greeter", ir: { framework: "langchain" } };
    if (path === "/workflows/wf1/datasets") return [{ id: "ds1", name: "Smoke", version: 2, examples: 2, splits: { "": 2 } }];
    if (path === "/datasets/ds1") return { id: "ds1", name: "Smoke", version: 2, items: [] };
    if (path === "/workflows/wf1/evaluators") return [{ id: "ev1", name: "same", kind: "exact", config: {}, threshold: null }];
    if (path === "/frameworks") return frameworks;
    if (path.startsWith("/workflows/wf1/experiments")) return experiments;
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true }));

const { EvaluationPage } = await import("./EvaluationPage");

const Where = () => <output data-testid="where">{useLocation().search}</output>;

function show(search: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/workflows/wf1/evaluation${search}`]}>
        <Routes><Route path="/workflows/:id/evaluation" element={<EvaluationPage />} /></Routes><Where /><DialogHost />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  posts.length = 0;
  frameworks = [];
  experiments = [];
  refuse = "";
});
afterEach(cleanup);

it("compares on as many frameworks as an experiment takes, and names those left out", async () => {
  frameworks = ["langchain", "echo", ...Array.from({ length: 11 }, (_, i) => `fw${i}`)].map((id) => ({ id, label: id.toUpperCase() }));
  show("?tab=experiments");
  await act(async () => { fireEvent.click(await screen.findByTestId("compare-frameworks")); });
  expect(screen.getAllByLabelText(/^target \d+ version$/)).toHaveLength(10);
  expect(screen.getByTestId("targets-full").textContent).toBe("An experiment compares at most 10 targets. Left out: FW9, FW10.");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "+ Add a version or variant" }).disabled).toBe(true);
});

it("starts one experiment for a double click", async () => {
  show("?tab=experiments");
  await screen.findByRole("option", { name: /Smoke/ });
  const run = screen.getByRole("button", { name: "▶ Run experiment" });
  await act(async () => { fireEvent.click(run, { detail: 1 }); });
  await act(async () => { fireEvent.click(run, { detail: 2 }); });
  expect(posts.map(([path]) => path)).toEqual(["/workflows/wf1/experiments"]);
});

it("counts the runs of an example that runs several times in the progress", async () => {
  const target = { label: "draft", examples: 4, runs: 12, completed: 11, pass_rate: 1, evaluators: [] };
  const once = { label: "v1", examples: 4, completed: 3, pass_rate: 1, evaluators: [] }; // from a server that gives no `runs`
  experiments = [{ id: "e1", name: "Three times", status: "running", repetitions: 3, summary: [target, target] }, { id: "e2", name: "Once", status: "running", summary: [once] }];
  show("?tab=experiments");
  const rows = (await screen.findByTestId("experiments")).querySelectorAll("tbody tr");
  expect([...rows].map((r) => r.querySelectorAll("td")[3].textContent)).toEqual(["22/24", "3/4"]); // it said 22/8
});

it("keeps the open tab in the address, so a reload or a copied link opens it", async () => {
  show("?tab=experiments&red_team=1");
  expect(await screen.findByRole("button", { name: "▶ Run red team" })).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Annotation queues" }));
  expect(screen.getByTestId("where").textContent).toBe("?tab=queues");
  expect(screen.getByRole("tab", { name: "Annotation queues" }).getAttribute("aria-selected")).toBe("true");
});

it("says what the latest action on a dataset was refused for, and nothing once one works", async () => {
  show("?tab=datasets");
  await act(async () => { fireEvent.click(await screen.findByText("Smoke")); });
  const add = await screen.findByRole("button", { name: /saved test cases/ });
  refuse = "from-test-cases";
  await act(async () => { fireEvent.click(add, { detail: 1 }); });
  expect((await screen.findByRole("alert")).textContent).toContain("refused");
  refuse = "";
  await act(async () => { fireEvent.click(add, { detail: 1 }); });
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("says why an evaluator was not deleted", async () => {
  show("?tab=evaluators");
  refuse = "/evaluators/ev1";
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Delete" })); });
  await act(async () => { fireEvent.click(document.querySelector("[data-testid=dialog] button.confirm")!); });
  expect((await screen.findByRole("alert")).textContent).toContain("refused");
});

it("opens another dataset at its latest version, whichever version of the last one was shown", async () => {
  const { apiFetch } = await import("../api/client");
  const usual = vi.mocked(apiFetch).getMockImplementation()!;
  const asked: string[] = [];
  vi.mocked(apiFetch).mockImplementation((async (path: string, init?: object) => {
    asked.push(path);
    if (path === "/workflows/wf1/datasets") return ["One", "Two"].map((name, i) => ({ id: `d${i + 1}`, name, version: 3, examples: 0, splits: {} }));
    if (path.endsWith("/versions")) return [3, 2, 1].map((number) => ({ id: `v${number}`, number, examples: number }));
    const of = /^\/datasets\/(d\d)(?:\?version=(\d))?$/.exec(path);
    if (of) return { id: of[1], name: of[1], version: Number(of[2] ?? 3), items: [] };
    return usual(path, init as never);
  }) as never);
  try {
    show("?tab=datasets");
    fireEvent.click(await screen.findByRole("button", { name: "One" }));
    await screen.findByRole("option", { name: /^v2/ });
    fireEvent.change(screen.getByLabelText("dataset version"), { target: { value: "2" } });
    expect(await screen.findByText("Older versions are read-only.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Two" }));
    expect(await screen.findByRole("heading", { name: "d2" })).toBeTruthy();
    expect(screen.queryByText("Older versions are read-only.")).toBeNull();
    expect(asked).not.toContain("/datasets/d2?version=2");
  } finally { vi.mocked(apiFetch).mockImplementation(usual); }
});

it("says why a dataset could not be exported", async () => {
  const { apiDownload } = await import("../api/client");
  vi.mocked(apiDownload).mockRejectedValueOnce(new Error("The server cannot be reached"));
  show("?tab=datasets");
  fireEvent.click(await screen.findByRole("button", { name: "Export" }));
  expect(await screen.findByText("The server cannot be reached")).toBeTruthy(); // nothing happened, and nothing was said
});
