// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../../api/client", () => ({ ApiError: class extends Error {}, apiFetch, API_BASE: "/api/v1" }));
vi.mock("../../api/session", () => ({
  can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, setProjectRole: () => {},
  useMe: (pick: (s: unknown) => unknown) => pick({ me: { email: "me@example.com" } }), ME: { role: "builder" },
}));

const SUPPORT = {
  key: "support_inbox", title: "Answer a support inbox", outcome: "Each e-mail gets a reply drafted", icon: "mail", share: false,
  makes: ["a workflow", "an e-mail trigger (off until you go live)"], notes: [],
  questions: [
    { id: "source", kind: "choice", label: "Where do the e-mails come in?", options: [{ value: "imap", label: "A mailbox we read" }, { value: "mailgun", label: "Mailgun" }] },
    { id: "mailbox", kind: "connection", label: "Which mailbox?", connection_kinds: ["imap"], when: { source: "imap" } },
    { id: "sign_off", kind: "text", label: "Sign the replies as", default: "The support team" },
    { id: "alert_to", kind: "emails", label: "Who hears when it stops working?" },
  ],
};
const FORM = { ...SUPPORT, key: "form_submissions", title: "Handle form submissions", questions: [] };
const APPLIED = {
  workflow_id: "wf_new", name: "Answer a support inbox", made: ["the workflow", "the sample test"], skipped: [],
  test_id: "tc_1", notes: [], trigger: { id: "tr_1", kind: "form", enabled: false, form_url: "/f/frm_abc" },
};
const OUTCOME = {
  waits_for: [{ step: "Manager approval", kind: "approval", value: "**Who:** Jane\nCharged twice" }],
  sends: [
    { step: "Send the reply", kind: "email", summary: "send an e-mail", fields: { to: ["jane@example.com"], subject: "Re: Charged twice", body: "Hello Jane,\n\nsorry.", in_reply_to: "<c4f1@mail>" } },
    { step: "Add to the log", kind: "row", summary: "add a row", fields: { table: "Support log", row: { category: "billing" } } },
  ],
  answer: "", result: [], stopped: null,
};
apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
  if (path === "/recipes") return [SUPPORT, FORM];
  if (path.endsWith("/action-connections") && !init?.method) {
    return [{ id: "acn_imap", name: "Support mailbox", kind: "imap", kind_label: "Mailbox (IMAP, for e-mail triggers)", status: "ok" },
            { id: "acn_smtp", name: "Outgoing", kind: "smtp", kind_label: "Mail server", status: "ok" }];
  }
  if (path.endsWith("/apply")) return APPLIED;
  if (path.endsWith("/test-cases/run")) return { passed: 1, failed: 0, results: [{ id: "tc_1", name: "s", passed: true, status: "interrupted", outcome: OUTCOME }] };
  return [];
});

const { WizardsPage } = await import("./WizardsPage");

afterEach(() => { cleanup(); apiFetch.mockClear(); });

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/wizards/:key?" element={<WizardsPage />} />
          <Route path="/workflows/:id" element={<p data-testid="editor">editor</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("outcome wizards (HELP-8)", () => {
  it("lists the jobs in plain words", async () => {
    renderAt("/wizards");
    expect((await screen.findByTestId("wizard-support_inbox")).textContent).toContain("Each e-mail gets a reply drafted");
    expect(screen.getByTestId("wizard-form_submissions")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/JSON|\{\{/);
  });

  it("asks with pickers, hides what does not apply, and sets the job up once per key", async () => {
    renderAt("/wizards/support_inbox");
    await screen.findByTestId("wizard-form");
    expect((screen.getByLabelText("Who hears when it stops working?") as HTMLInputElement).value).toBe("me@example.com");
    expect((screen.getByRole("button", { name: "Set it up" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("wizard-missing").textContent).toContain("Which mailbox?");
    const picker = await screen.findByLabelText("Which mailbox?");
    expect([...(picker as HTMLSelectElement).options].map((o) => o.textContent)).toEqual(["Choose one…", "Support mailbox (Mailbox (IMAP, for e-mail triggers))"]); // only mailboxes
    fireEvent.change(picker, { target: { value: "acn_imap" } });
    fireEvent.click(screen.getByLabelText("Mailgun"));
    expect(screen.queryByLabelText("Which mailbox?")).toBeNull(); // Mailgun posts the mail: no mailbox to read
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Set it up" })); });
    const [path, init] = apiFetch.mock.calls.find(([p]) => String(p).endsWith("/apply"))!;
    expect(path).toBe("/projects/prj_default/recipes/support_inbox/apply");
    expect(init.json).toEqual({ answers: { source: "mailgun", sign_off: "The support team", alert_to: "me@example.com" } });
    expect(init.headers["Idempotency-Key"]).toBeTruthy();

    const done = await screen.findByTestId("wizard-done");
    expect(done.textContent).toContain("is set up");
    expect(screen.getByTestId("wizard-form-link").textContent).toContain("/f/frm_abc");
    await act(async () => { fireEvent.click(screen.getByTestId("wizard-sample")); });
    expect((await screen.findByTestId("wizard-sample-ok")).textContent).toContain("waits for a person");
    const run = apiFetch.mock.calls.find(([p]) => String(p).endsWith("/test-cases/run"))!;
    expect(run[1].json).toEqual({ ids: ["tc_1"], outcome: true });
    // N6: what it would really do, to be read as it would arrive
    const outcome = screen.getByTestId("wizard-outcome");
    expect(outcome.textContent).toContain("“Manager approval” asks a person and shows them:Who: Jane");
    expect(screen.getByTestId("would-send-email").textContent).toBe(
      "It would send this e-mail (step “Send the reply”)Tojane@example.comSubjectRe: Charged twiceTextHello Jane,sorry.");
    expect(screen.getByTestId("would-send-row").textContent).toContain("TableSupport logRowCategorybilling");
    expect(screen.getByTestId("wizard-nothing-sent").textContent).toContain("Nothing was sent or saved");
    fireEvent.click(screen.getByTestId("wizard-go-live"));
    expect(await screen.findByTestId("editor")).toBeTruthy(); // the workflow, with the Go-live checklist open
  });

  it("adds a missing connection of the kind the question wants, in place", async () => {
    renderAt("/wizards/support_inbox");
    await screen.findByLabelText("Which mailbox?");
    fireEvent.click(screen.getByRole("button", { name: "+ Add a new one" }));
    const form = await screen.findByTestId("new-connection-mailbox");
    const kinds = [...(form.querySelector("select[aria-label=Kind]") as HTMLSelectElement).options].map((o) => o.value);
    expect(kinds).toEqual(["imap"]);
  });

  it("says when there is no such wizard", async () => {
    renderAt("/wizards/nope");
    expect((await screen.findByText(/There is no wizard/)).textContent).toContain("nope");
  });
});
