// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const posts: string[] = [];
let triggers: { id: string; kind: string; deployment_id: string | null; enabled?: boolean }[] = [];
const patches: [string, unknown][] = [];
let breaking: { severity: string; message: string }[] = []; // what the draft changes for callers of the live version
let held = true; // the environment's rule holds a publish for approval
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "PATCH") { patches.push([path, init.json]); return {}; }
    if (path.endsWith("/triggers")) return triggers;
    if (path === "/workflows/wf_1/versions/ver_1/contract-diff/draft") return breaking;
    if (init?.method === "POST") {
      posts.push(path);
      if (path.endsWith("/publish") && !held) {
        return { deployment: { id: "d1", environment: "prod", semver: "1.1.0", active: true }, api_key: "ac_live_key", checklist: [] };
      }
      if (path.endsWith("/publish")) return { request: { semver: "1.1.0", required_approvals: 1, environment: "prod" }, checklist: [{ name: "tests", ok: true, detail: "1/1 test case(s) pass" }] };
      return { callback_secret: "whsec_shown_once" };
    }
    if (path.endsWith("/deployments")) return [{ id: "d1", environment: "prod", version_id: "ver_1", semver: "1.0.0", active: true, key_prefix: "ac_x" }];
    if (path === "/org/settings") return { offered_environments: ["prod"] };
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("./ConnectSection", () => ({ ConnectSection: () => null }));
vi.mock("./DeploymentOAuth", () => ({ DeploymentOAuth: () => null }));
vi.mock("./SystemRecordSection", () => ({ SystemRecordSection: () => null }));
vi.mock("./EnvironmentLadder", () => ({ EnvironmentLadder: () => null }));
vi.mock("./RolloutSection", () => ({ RolloutSection: () => null }));
vi.mock("./ApprovalSection", async (orig) => ({ ...(await orig<object>()), ApprovalSection: () => null }));
const wf = {
  id: "wf_1", name: "w", nodes: [], edges: [], resources: [],
  state: { channels: [{ name: "question", io: "in", type: { type: "string" } }] },
  metadata: { sample_input: { question: "What's a graph?" } },
};
vi.mock("../editor/store", () => ({ useEditor: { getState: () => ({ flush: async () => undefined, wf }) } }));
const answer = vi.fn(async () => true);
vi.mock("../ui/dialog", () => ({ confirmDialog: (...a: unknown[]) => answer(...(a as [])), promptDialog: vi.fn() }));

const { PublishSection, curlExample } = await import("./PublishSection");
const { useUi } = await import("../editor/ui");
const { MemoryRouter } = await import("react-router");
afterEach(() => { cleanup(); held = true; breaking = []; answer.mockClear(); posts.length = 0; patches.length = 0; triggers = []; });

it("creates a deployment's callback secret after asking, and shows it once", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PublishSection wfId="wf_1" />
    </QueryClientProvider>,
  );
  const button = await screen.findByRole("button", { name: "Callback secret" });
  answer.mockResolvedValueOnce(false);
  await act(async () => { fireEvent.click(button); });
  expect(posts).toEqual([]); // the person said no: the secret in use keeps signing
  await act(async () => { fireEvent.click(button); });
  expect(posts).toEqual(["/deployments/d1/callback-secret"]);
  expect((await screen.findByTestId("callback-secret")).textContent).toContain("whsec_shown_once");
});

it("says that a workflow without steps does nothing, and only then", async () => {
  held = false;
  const publish = async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><PublishSection wfId="wf_1" /></MemoryRouter></QueryClientProvider>);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Publish to prod" })); });
    await screen.findByTestId("publish-checklist");
  };
  await publish();
  expect(screen.getByTestId("publish-empty").textContent).toContain("no steps");
  cleanup();
  (wf.nodes as unknown[]).push({ id: "n1" });
  await publish();
  expect(screen.queryByTestId("publish-empty")).toBeNull();
  wf.nodes.length = 0;
});

it("a publish the environment's rule holds for approval says it waits, with its checklist", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PublishSection wfId="wf_1" />
    </QueryClientProvider>,
  );
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Publish to prod" })); });
  expect((await screen.findByTestId("publish-waiting")).textContent).toContain("v1.1.0 waits for 1 approval(s) before it goes live in prod");
  expect(screen.getByTestId("publish-checklist").textContent).toContain("1/1 test case(s) pass");
  expect(screen.queryByTestId("api-key")).toBeNull();
});

it("after a publish says it is live, leads to what comes next, and refreshes Live", async () => {
  held = false;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidated = vi.spyOn(qc, "invalidateQueries");
  render(<QueryClientProvider client={qc}><MemoryRouter><PublishSection wfId="wf_1" /></MemoryRouter></QueryClientProvider>);
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Publish to prod" })); });
  const done = await screen.findByTestId("publish-done");
  expect(done.textContent).toContain("v1.1.0 is live in prod");
  expect(invalidated.mock.calls.map(([f]) => (f as { queryKey: unknown[] }).queryKey[0])).toEqual(expect.arrayContaining(["live", "go-live"]));
  fireEvent.click(screen.getByRole("button", { name: "Send its results and failures" }));
  expect(useUi.getState().publish).toBe("notify");
  fireEvent.click(screen.getByRole("button", { name: "Start it from outside" }));
  expect(useUi.getState().publish).toBe("triggers");
  // the first call sends the sample input, not {}
  expect(screen.getByTestId("api-curl").textContent).toContain(`-d '{"input":{"question":"What'\\''s a graph?"}}'`);
});

it("asks before a publish that breaks callers of the live version, and publishes nothing on no", async () => {
  held = false;
  breaking = [{ severity: "breaking", message: "output field 'out' was removed" }, { severity: "compatible", message: "output field 'new' was added" }];
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><PublishSection wfId="wf_1" /></MemoryRouter>
    </QueryClientProvider>,
  );
  const button = await screen.findByRole("button", { name: "Publish to prod" });
  answer.mockResolvedValueOnce(false);
  await act(async () => { fireEvent.click(button); });
  const [asked] = answer.mock.calls[0] as unknown as [{ title: string; body: React.ReactElement; danger: boolean }];
  expect(asked).toMatchObject({ title: "Publish a breaking change to prod?", danger: true });
  expect(render(asked.body).getByTestId("breaking-changes").textContent).toContain("output field 'out' was removed");
  expect(screen.queryByText("output field 'new' was added")).toBeNull();
  expect(posts).toEqual([]);
  await act(async () => { fireEvent.click(button); }); // yes this time
  expect(posts).toEqual(["/workflows/wf_1/publish"]);
});

it("after a publish, offers to let what still runs the draft run the published version (P3)", async () => {
  held = false;
  triggers = [{ id: "t_form", kind: "form", deployment_id: null }, { id: "t_cron", kind: "cron", deployment_id: "d1" }];
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><PublishSection wfId="wf_1" /></MemoryRouter>
    </QueryClientProvider>,
  );
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Publish to prod" })); });
  expect((await screen.findByTestId("publish-drafts")).textContent).toContain("One thing that starts this workflow still runs the draft");
  expect(patches).toEqual([]); // offered, not done behind their back
  await act(async () => { fireEvent.click(screen.getByTestId("publish-bind")); });
  expect(patches).toEqual([["/triggers/t_form", { environment: "prod" }]]); // the schedule keeps its own
  expect((await screen.findByTestId("publish-bound")).textContent).toContain("prod v1.1.0");
});

it("unpublishing says which triggers stop with it", async () => {
  triggers = [{ id: "t_form", kind: "form", deployment_id: "d1", enabled: true }, { id: "t_off", kind: "cron", deployment_id: "d1", enabled: false }, { id: "t_draft", kind: "cron", deployment_id: null, enabled: true }];
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><PublishSection wfId="wf_1" /></MemoryRouter>
    </QueryClientProvider>,
  );
  answer.mockResolvedValueOnce(false);
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Unpublish" })); });
  const [asked] = answer.mock.calls[0] as unknown as [{ body: string }];
  expect(asked.body).toContain("its share link and app are switched off. One trigger that runs it starts nothing");
});

it("the curl example sends the workflow's sample input", () => {
  expect(curlExample("https://ac.example", "d1", "k", null)).toContain(`-d '{"input":{}}'`);
  const text = curlExample("https://ac.example", "d1", "k", wf as never);
  expect(text).toContain("https://ac.example/api/v1/deployments/d1/runs/wait");
  expect(text).toContain('"question":"What');
});
