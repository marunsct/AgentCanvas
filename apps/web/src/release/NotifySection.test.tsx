// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../editor/store", () => ({
  useEditor: (pick: (s: unknown) => unknown) => pick({ wf: { state: { channels: [{ name: "ticket", io: "in" }, { name: "summary", io: "out" }] } } }),
}));

const SAVED = {
  id: "rnr_1", events: ["failure", "recovery"], channel: "slack", to: [], target_hint: "hooks.slack.com", trigger_id: "tr1",
  deployment_id: null, consecutive: 3, fields: [], note: "", enabled: true, alerting: true,
  last: { event: "failure", status: "delivered", at: "2027-01-15T08:00:00Z", error: null },
};
let rules: unknown[] = [];
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: { rules?: unknown[] } }) => {
  if (path.endsWith("/notify-rules/test")) return { ok: false, error: "hooks.slack.com answered HTTP 404" };
  if (path.endsWith("/notify-rules") && init?.method === "PUT") return { rules: init.json?.rules ?? [], email_available: false, secrets: {} };
  if (path.endsWith("/notify-rules")) return { rules, email_available: false, secrets: {} };
  if (path.endsWith("/triggers")) return [{ id: "tr1", kind: "cron", enabled: true, config: { schedule: "0 9 * * 1-5" } }, { id: "tr_f", kind: "form", enabled: true, config: { title: "Expense request" } }];
  return [];
});

const { NotifySection, describeRule } = await import("./NotifySection");

afterEach(() => { cleanup(); apiFetch.mockClear(); rules = []; });

function renderIt() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NotifySection wfId="wf_1" /></QueryClientProvider>);
}

describe("Publish › Results & alerts (HELP-2)", () => {
  it("says what each rule does in plain words, and that it is failing", async () => {
    rules = [SAVED];
    renderIt();
    const rule = await screen.findByTestId("notify-rule");
    expect(rule.textContent).toContain("Send after 3 failures in a row and when it works again to Slack (hooks.slack.com)");
    expect(rule.textContent).toContain("only for the schedule");
    expect(rule.textContent).toContain("failing");
    expect(rule.textContent).toContain("Last message (failure): delivered");
  });

  it("calls a form a form", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "+ Send results or alerts" }));
    expect(await screen.findByRole("option", { name: "the form “Expense request”" })).toBeTruthy();
    expect(describeRule({ ...SAVED, trigger_id: "tr_f" } as never, [{ id: "tr_f", kind: "form", config: {} } as never])).toContain("only for its form");
  });

  it("adds a rule from plain choices, without JSON, keeping the others", async () => {
    rules = [SAVED];
    renderIt();
    await screen.findByTestId("notify-rule");
    fireEvent.click(screen.getByRole("button", { name: "+ Send results or alerts" }));
    expect((screen.getByRole("option", { name: "E-mail" }) as HTMLOptionElement).disabled).toBe(true); // no mail server
    fireEvent.click(screen.getByLabelText("Every result"));
    fireEvent.change(screen.getByLabelText("address"), { target: { value: "https://hooks.slack.com/services/T/B/x" } });
    fireEvent.click(screen.getByLabelText("summary"));
    fireEvent.change(screen.getByLabelText("note"), { target: { value: "Daily summary" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    const put = apiFetch.mock.calls.find(([, init]) => init?.method === "PUT")!;
    const sent = (put[1] as { json: { rules: Record<string, unknown>[] } }).json.rules;
    expect(sent[0]).toMatchObject({ id: "rnr_1", channel: "slack" });
    expect(sent[0].url).toBeUndefined(); // the saved address is kept, never sent back
    expect(sent[1]).toMatchObject({
      events: ["failure", "success"], channel: "slack", url: "https://hooks.slack.com/services/T/B/x", fields: ["summary"],
      note: "Daily summary", trigger_id: null, consecutive: 1,
    });
  });

  it("says why a test message did not arrive", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "+ Send results or alerts" }));
    fireEvent.change(screen.getByLabelText("address"), { target: { value: "https://hooks.slack.com/services/T/B/x" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send a test" })); });
    expect((await screen.findByRole("alert")).textContent).toContain("The test did not arrive: hooks.slack.com answered HTTP 404");
  });

  it("describes e-mail rules and environment rules", () => {
    const r = { ...SAVED, channel: "email", to: ["a@x.com", "b@x.com"], events: ["success"], trigger_id: null, deployment_id: "dep_1" };
    expect(describeRule(r as never, [], [{ id: "dep_1", environment: "prod" } as never]))
      .toBe("Send every result by e-mail to a@x.com, b@x.com — only for the published prod version.");
  });
});
