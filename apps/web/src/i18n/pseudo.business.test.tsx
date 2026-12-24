// @vitest-environment jsdom
/** The screens a business user works in (N8), in the pseudo-locale: the wizards with every kind of question and
 * connection, what a wizard made and its sample, the Inbox with every kind of item, a release and what was withdrawn,
 * and who is told. Text that came from no message is named here, wherever in the code it was written. The fixtures'
 * own text stands in ⟦ ⟧ (`d`), as a message does, so only the app's own words can be left over. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "./index";
import { leftovers } from "./leftovers";

const d = (s: string) => `⟦${s}⟧`; // the fixture's own text
const now = new Date().toISOString();
const answers = vi.hoisted(() => new Map<string, unknown>());
vi.mock("../api/client", () => ({
  ApiError: class extends Error {}, API_BASE: "/api/v1", authFetch: vi.fn(), apiDownload: vi.fn(),
  apiFetch: vi.fn(async (path: string) => {
    const found = answers.get(path);
    if (found instanceof Error) throw found;
    return found ?? [];
  }),
}));
vi.mock("../api/session", () => ({
  can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, setProjectRole: () => {},
  useMe: (pick: (s: unknown) => unknown) => pick({ me: { email: "", role: "admin" } }), ME: { role: "admin" },
}));

const { WizardsPage } = await import("../app/wizards/WizardsPage");
const { InboxPage } = await import("../inbox/InboxPage");
const { WaitingPage } = await import("../inbox/WaitingPage");
const { GoLive } = await import("../release/GoLive");
const { FormStatusPage } = await import("../forms/FormStatusPage");
const { YourNotices } = await import("../settings/YourNotices");
const { NotificationSettings } = await import("../settings/NotificationSettings");
const { ActionConnections } = await import("../settings/ActionConnections");

const P = "/projects/prj_default";
const KINDS = ["smtp", "imap", "http_auth", "slack_webhook", "slack_bot", "teams_webhook", "webhook"];
const RECIPE = {
  key: "k", title: d("Job"), outcome: d("It does it"), icon: "mail", share: null, makes: [d("a workflow")], notes: [d("Note")],
  questions: [
    { id: "source", kind: "choice", label: d("Where"), help: d("Help"), options: [{ value: "a", label: d("Here"), help: d("Help") }] },
    { id: "box", kind: "connection", label: d("Which"), connection_kinds: KINDS },
    { id: "kb", kind: "knowledge_base", label: d("Docs"), required: false },
    { id: "table", kind: "table", label: d("Table"), required: false },
    { id: "who", kind: "emails", label: d("Who"), required: false },
    { id: "at", kind: "time", label: d("When"), default: "08:30" },
    { id: "text", kind: "text", long: true, label: d("Text"), required: false },
  ],
};

beforeEach(async () => {
  answers.clear();
  localStorage.setItem("agentcanvas.locale", "pseudo");
  await setLocale("pseudo");
});
afterEach(async () => { cleanup(); localStorage.clear(); await setLocale("en"); });

function show(ui: React.ReactNode, at = "/") {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}
const wizards = <Routes><Route path="/wizards/:key?" element={<WizardsPage />} /></Routes>;
/** Example addresses and values are the same in every language. */
const EXAMPLES = ["name@example.com, another@example.com", "support@example.com", "smtp.example.com", "imap.example.com",
  "https://api.example.com/me", "api.example.com", "https://hooks.slack.com/services/…", "https://…", "#support", "xoxb-…", "X-API-Key"];

describe("a business user's screens in the pseudo-locale", () => {
  it("the wizards: the gallery, one that does not exist, every kind of question", async () => {
    answers.set("/recipes", [RECIPE]);
    const gallery = show(wizards, "/wizards");
    await screen.findByTestId("wizard-k");
    expect(leftovers(gallery.container, [])).toEqual([]);
    cleanup();
    const none = show(wizards, "/wizards/x");
    await screen.findByRole("link");
    expect(leftovers(none.container, [])).toEqual([]);
    cleanup();
    answers.set(`${P}/action-connections`, [{ id: "c1", name: d("Mail"), kind: "imap", kind_label: "Mailbox", status: "failed" }]);
    const form = show(wizards, "/wizards/k");
    await screen.findByTestId("no-knowledge");
    await screen.findByTestId("no-tables");
    expect(leftovers(form.container, EXAMPLES)).toEqual([]);
  });

  it("a new connection of every kind, and a connection that could not be added", async () => {
    answers.set("/recipes", [RECIPE]);
    const { container } = show(wizards, "/wizards/k");
    fireEvent.click(within(await screen.findByTestId("question-box")).getByRole("button"));
    const box = await screen.findByTestId("new-connection-box");
    const kind = () => [...box.querySelectorAll("select")].find((s) => [...s.options].some((o) => o.value === "imap"))!;
    for (const k of KINDS) {
      fireEvent.change(kind(), { target: { value: k } });
      expect(leftovers(container, [...EXAMPLES, "dev", "staging", "prod"]), k).toEqual([]);
    }
  });

  it("what a wizard made, and what its sample would send", async () => {
    answers.set("/recipes", [{ ...RECIPE, questions: [] }]);
    answers.set(`${P}/recipes/k/apply`, {
      workflow_id: "wf", name: d("Job"), made: [d("a workflow")], skipped: [d("results")], test_id: "tc", notes: [],
      trigger: { id: "t", kind: "form", enabled: false, form_url: "/f/1", secret_url: "/v1/hooks/1", url: "/v1/hooks/1" },
    });
    const kinds = ["email", "message", "row", "connector", "http", "tool"];
    answers.set("/workflows/wf/test-cases/run", { results: [{ id: "tc", passed: true, status: "interrupted", outcome: {
      waits_for: [{ step: d("Check"), kind: "approval", value: { [d("who")]: d("Ada") } }, { step: d("Ask"), kind: "input", value: d("Why?") }],
      sends: kinds.map((k) => ({ step: d("Send"), kind: k, summary: d("send"), // a tool's arguments keep their own names
        fields: k === "tool" ? { [d("arg")]: d("a") } : { to: [d("a")], subject: d("s"), body: d("b"), text: d("t") } })),
      answer: d("Hello"), result: [{ field: "x", label: d("X"), value: d("y") }], stopped: d("why"),
    } }] });
    const { container } = show(wizards, "/wizards/k");
    await act(async () => { fireEvent.click(await screen.findByTestId("wizard-create")); });
    await screen.findByTestId("wizard-done");
    await act(async () => { fireEvent.click(screen.getByTestId("wizard-sample")); });
    await screen.findByTestId("wizard-sample-ok");
    expect(leftovers(container, ["http://localhost:3000/api/v1/hooks/1", "http://localhost:3000/f/1"])).toEqual([]);
  });

  it("the Inbox: every kind of item, one you may not decide, a release, what was withdrawn and an error", async () => {
    const item = { workflow_id: "wf_1", workflow_name: d("Triage"), project_id: "prj_2", project_name: d("Ops"), thread_id: "t", run_id: "r",
      node_label: d("Check"), created_at: now, may_decide: true, status: "pending" };
    answers.set("/inbox", [
      { ...item, id: "a", kind: "approval", payload: { value: d("text") }, batch_id: "b", batch_name: d("f.csv"), batch_row: 3 },
      { ...item, id: "a2", kind: "approval", payload: { value: { [d("sum")]: 180, [d("ok")]: true } }, canvas_node_id: "n" },
      { ...item, id: "b", kind: "input", payload: { prompt: d("Which?") }, deciders: d("lee"), may_decide: false, why_not: d("no") },
      { ...item, id: "c", kind: "tool_approval", payload: { action_requests: [{ name: d("pay"), args: { [d("sum")]: 5 } }] } },
      { ...item, id: "e", kind: "timer", payload: { event: d("paid"), key: d("7"), due_at: "2030-01-02T09:00:00Z" } },
      { ...item, id: "f", kind: "timer", payload: {}, workflow_id: null, node_label: null, project_id: null },
    ]);
    answers.set("/inbox?status=withdrawn&limit=50", [{ ...item, id: "w", kind: "approval", payload: {}, node_label: null, decided_at: now }]);
    answers.set("/inbox/notices", { mail: true, organisation: [], mine: false, address: "", may_set_organisation: false });
    answers.set("/release-requests?status=pending", [{
      id: "rrq_1", workflow_id: "wf_1", workflow_name: d("Greeter"), semver: "1.2.0", environment: d("prod"), action: "promote",
      status: "pending", required_approvals: 2, approvals: [], message: "", may_approve: false, may_reject: true, may_withdraw: true,
      why_not: d("your own"), created_at: now, expires_at: now,
      evidence: { taken_at: now, version: { semver: "1.2.0" }, live: { semver: "1.1.0" }, checklist: [], gate: null, override_reason: d("late"),
        diff: { summary: d("one step"), added: [d("x")], removed: [d("x")], changed: [d("x")], breaking: [d("x")], copilot: [d("x")] },
        red_team: { name: d("Set"), ended_at: null, targets: [{ label: d("t"), pass_rate: 0.9 }, { label: d("u"), pass_rate: null }] } },
    }]);
    const page = show(<InboxPage />, "/inbox?item=gone&release=gone");
    await screen.findByTestId("inbox-withdrawn");
    await screen.findByTestId("release-request");
    await screen.findByTestId("inbox-gone");
    expect(screen.getAllByTestId("inbox-item")).toHaveLength(6);
    expect(leftovers(page.container, [])).toEqual([]);
    // editing what is asked, as fields and as JSON
    for (const button of within(screen.getAllByTestId("inbox-item")[1]).getAllByRole("button")) fireEvent.click(button);
    expect(leftovers(page.container, [])).toEqual([]);
    cleanup();
    answers.set("/inbox", new Error(d("no network")));
    const broken = show(<InboxPage />);
    await screen.findByRole("alert");
    expect(leftovers(broken.container, [])).toEqual([]);
    cleanup();
    answers.clear();
    const empty = show(<InboxPage />);
    await screen.findByTestId("inbox-empty");
    expect(leftovers(empty.container, [])).toEqual([]);
  });

  it("what waits for someone who only runs apps, and a decision that was refused", async () => {
    const item = (id: string, kind: string, payload: unknown, over = {}) =>
      ({ id, kind, payload, title: d("Refunds"), step: d("Approve"), created_at: now, preview: false, ...over });
    answers.set("/waiting", { items: [item("w1", "approval", { value: d("80 euros") }, { preview: true }), item("w2", "input", { question: d("Which?") }, { step: null })] });
    answers.set("/waiting/w1/decision", new Error(d("the server's own words")));
    show(<WaitingPage />, "/waiting?item=gone");
    const [first] = await screen.findAllByTestId("waiting-item");
    fireEvent.click(within(first).getAllByRole("button")[0]);
    await within(first).findByRole("alert");
    expect(leftovers(document.body, [])).toEqual([]);
    cleanup();
    answers.set("/waiting", { items: [] });
    show(<WaitingPage />, "/waiting");
    await screen.findByTestId("waiting-empty");
    expect(leftovers(document.body, [])).toEqual([]);
  });

  it("the Go-live list, and how a sent form is going", async () => {
    answers.set("/workflows/wf_1/go-live", { workflow_id: "wf_1", ready: true, done: 1, total: 2, checks: [
      { id: "model", title: d("The model"), status: "ok", why: d("It answers.") },
      { id: "trigger", title: d("Something starts it"), status: "warn", why: d("The draft."), fix: { kind: "open", label: d("Look"), to: "run" } },
    ] });
    show(<GoLive wfId="wf_1" outside />);
    await screen.findByTestId("go-live-look");
    expect(leftovers(document.body, [])).toEqual([]);
    cleanup();
    for (const state of ["waiting", "done", "declined", "stopped"]) {
      const says = { title: d("Ask us"), state, sent_at: now, until: now, locale: "pseudo", answer: state === "done" ? [{ label: d("Reply"), kind: "text", value: d("Yes") }] : [] };
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(says), { status: 200 })));
      show(<FormStatusPage />);
      await screen.findByTestId("form-status");
      expect(leftovers(document.body, []), state).toEqual([]);
      cleanup();
    }
    vi.unstubAllGlobals();
  });

  it("who is told, and the connections page", async () => {
    answers.set("/inbox/notices", { mail: true, organisation: ["email", "slack", "teams", "webhook"], mine: true, address: d("me@example.com"), may_set_organisation: true });
    const mine = show(<YourNotices />);
    await screen.findByRole("checkbox");
    expect(leftovers(mine.container, [])).toEqual([]);
    cleanup();
    answers.set("/org/notifications", { email: { enabled: true, to: [], available: false }, slack: true, teams: true, webhook_url: "https://example.com", webhook_secret_set: true });
    const all = show(<NotificationSettings />);
    await screen.findAllByRole("checkbox");
    // names of settings and headers, and the example addresses, are the same in every language
    const names = ["AGENTCANVAS_SMTP_HOST", "AGENTCANVAS_SMTP_FROM", "X-AgentCanvas-Signature: sha256=…",
      "<X-AgentCanvas-Timestamp>.<body>", "actions", "approvals@example.com", "https://example.com/approvals",
      "https://hooks.slack.com/services/…", "https://….logic.azure.com/workflows/…", "https://example.com"];
    expect(leftovers(all.container, names)).toEqual([]);
    cleanup();
    answers.set(`${P}/action-connections`, ["ok", "failed", "untested"].map((status, i) => (
      { id: `c${i}`, name: d("Mail"), kind: KINDS[i], kind_label: "x", status, config: {}, secrets_set: [], environment: null })));
    const list = show(<ActionConnections />);
    await screen.findByRole("table");
    expect(leftovers(list.container, [])).toEqual([]);
  });
});
