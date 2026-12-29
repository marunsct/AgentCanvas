// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../../api/client", () => ({ ApiError: class extends Error {}, apiFetch, API_BASE: "/api/v1" }));
const who = vi.hoisted(() => ({ admin: true }));
vi.mock("../../api/session", () => ({
  can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => who.admin, setProjectRole: () => {},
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
const DIGEST = {
  ...SUPPORT, key: "folder_digest", title: "Sum up a folder", apps: ["google_drive"],
  questions: [
    { id: "folder", kind: "item", label: "Which folder?", connector: "google_drive", owner: "search_files", field: "folder_id", fields: ["folder_id"],
      picking: { title: "a folder", folders: true, address: "/folders/([^/?]+)" }, addresses: { folder_id: "/folders/([^/?]+)" } },
    { id: "where", kind: "choice", label: "Where should it be posted?", default: "slack",
      options: [{ value: "slack", label: "A Slack channel", connector: "slack" }, { value: "teams", label: "A Teams channel", connector: "microsoft_teams" }] },
    { id: "slack_channel", kind: "item", label: "Which Slack channel?", when: { where: "slack" } },
  ],
};
const REPORT = {
  ...SUPPORT, key: "morning_report", title: "Send a report",
  questions: [{ id: "table", kind: "table", label: "Which table?" }],
};
const SHEET = {
  ...SUPPORT, key: "sheet_report", title: "Report on a sheet",
  questions: [{ id: "google_sheet", kind: "item", label: "Which sheet?", connector: "google_sheets", owner: "read_rows", field: "sheet",
    fields: ["spreadsheet_id", "sheet"], picking: { title: "a sheet (tab)", needs: ["spreadsheet_id"] }, addresses: { spreadsheet_id: "/d/([A-Za-z0-9_-]{20,})" } }],
};
const app = (id: string, title: string, enabled: boolean, service: string | null) => ({ id, title, org: { enabled }, connection: { service }, actions: [] });
const APPS = {
  enabled: true, ask: ["Ana Admin"],
  connectors: [app("google_drive", "Google Drive", false, null), app("slack", "Slack", true, null), app("microsoft_teams", "Microsoft Teams", true, "active")],
};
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
// what the sample run answers in one test: by its path, not the next call (a one-off value went to whichever call came
// next, and on a slow machine that was another test's /recipes)
let sampleRun: unknown = null;
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: unknown }) => {
  if (path === "/recipes") return [SUPPORT, FORM, DIGEST, REPORT, SHEET];
  if (path.endsWith("/tables")) return [{ id: "tbl_1", name: "Sales", columns: ["Day"], rows: 12 }];
  if (path === "/connectors") return APPS;
  if (path === "/connectors/google_drive/options/search_files") return { options: [{ id: "F1", label: "Board papers" }], account: "service" };
  if (path.endsWith("/action-connections") && !init?.method) {
    return [{ id: "acn_imap", name: "Support mailbox", kind: "imap", kind_label: "Mailbox (IMAP, for e-mail triggers)", status: "ok" },
            { id: "acn_smtp", name: "Outgoing", kind: "smtp", kind_label: "Mail server", status: "ok" }];
  }
  if (path.endsWith("folder_digest/apply")) {
    return { ...APPLIED, trigger: null, ask: ["Ana Admin"], waiting: [{ connector: "google_drive", title: "Google Drive", problem: "off", detail: "Google Drive is not switched on" }] };
  }
  if (path.endsWith("/apply")) return APPLIED;
  if (path.endsWith("/test-cases/run")) return sampleRun ?? { passed: 1, failed: 0, results: [{ id: "tc_1", name: "s", passed: true, status: "interrupted", outcome: OUTCOME }] };
  return [];
});

const { WizardsPage } = await import("./WizardsPage");

afterEach(() => { cleanup(); apiFetch.mockClear(); who.admin = true; sampleRun = null; });

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/wizards/:key?" element={<WizardsPage />} />
          <Route path="/workflows/:id" element={<p data-testid="editor">editor</p>} />
          <Route path="/workflows/:id/go-live" element={<p data-testid="go-live-page">go live</p>} />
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
    expect(screen.getByTestId("wizard-form-link").textContent!.split("/f/frm_abc")).toHaveLength(2); // the address once, beside Copy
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
    expect(await screen.findByTestId("go-live-page")).toBeTruthy(); // the checklist, not the canvas
  });

  it("says a folder's link can be pasted while its app is not connected (P5)", async () => {
    renderAt("/wizards/folder_digest");
    expect((await screen.findByTestId("picker-paste")).textContent).toBe(
      "Google Drive is not connected yet, so there is no list to choose from. Paste its link into the field for now, or type its ID: you can change it later.");
    fireEvent.change(screen.getByLabelText(/Or type its folder ID/), { target: { value: "https://drive.google.com/drive/folders/F42?usp=x" } });
    expect((screen.getByLabelText(/Or type its folder ID/) as HTMLInputElement).value).toBe("F42");
  });

  it("adds a missing connection of the kind the question wants, in place", async () => {
    renderAt("/wizards/support_inbox");
    await screen.findByLabelText("Which mailbox?");
    fireEvent.click(screen.getByRole("button", { name: "+ Add a new one" }));
    const form = await screen.findByTestId("new-connection-mailbox");
    const kinds = [...(form.querySelector("select[aria-label=Kind]") as HTMLSelectElement).options].map((o) => o.value);
    expect(kinds).toEqual(["imap"]);
  });

  it("saves that connection without sending the wizard, and keeps the answers given so far", async () => {
    renderAt("/wizards/support_inbox");
    await screen.findByLabelText("Which mailbox?");
    fireEvent.change(screen.getByLabelText("Sign the replies as"), { target: { value: "Ana" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add a new one" }));
    const box = await screen.findByTestId("new-connection-mailbox");
    // a browser answers a form inside a form by loading the page again (jsdom does not): there is none
    expect(screen.getByTestId("wizard-form").querySelector("form")).toBeNull();
    const name = box.querySelector("input[aria-label=Name]") as HTMLInputElement;
    fireEvent.change(name, { target: { value: "New mailbox" } });
    apiFetch.mockResolvedValueOnce({ id: "acn_imap", name: "New mailbox", kind: "imap", status: "unknown" });
    let sent = true;
    await act(async () => { sent = fireEvent.keyDown(name, { key: "Enter" }); });
    expect(sent).toBe(false); // Enter saves the connection, not the wizard
    const call = apiFetch.mock.calls.find(([p, i]) => String(p).endsWith("/action-connections") && i?.method === "POST")!;
    expect(call[1].json).toMatchObject({ name: "New mailbox", kind: "imap" });
    expect(apiFetch.mock.calls.some(([p]) => String(p).endsWith("/apply"))).toBe(false);
    expect(screen.queryByTestId("new-connection-mailbox")).toBeNull();
    expect((screen.getByLabelText("Which mailbox?") as HTMLSelectElement).value).toBe("acn_imap");
    expect((screen.getByLabelText("Sign the replies as") as HTMLInputElement).value).toBe("Ana");
  });

  it("takes the pasted link of the spreadsheet a sheet is in", async () => {
    renderAt("/wizards/sheet_report");
    const typed = (await screen.findByLabelText(/spreadsheet ID/)) as HTMLInputElement;
    fireEvent.change(typed, { target: { value: "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=0" } });
    expect(typed.value).toBe("1AbCdEfGhIjKlMnOpQrStUvWxYz012345");
  });

  it("does not say a sample worked that stopped on the way", async () => {
    renderAt("/wizards/form_submissions");
    await act(async () => { fireEvent.click(await screen.findByTestId("wizard-create")); });
    sampleRun = { passed: 1, failed: 0, results: [
      { id: "tc_1", name: "s", passed: true, status: "interrupted", outcome: { ...OUTCOME, sends: [], stopped: "a step failed" } }] };
    const sample = await screen.findByTestId("wizard-sample"); // shown once the set-up has answered
    await act(async () => { fireEvent.click(sample); });
    expect((await screen.findByTestId("wizard-outcome")).textContent).toContain("could not be followed further: a step failed");
    expect(screen.queryByTestId("wizard-sample-ok")).toBeNull();
  });

  it("says when there is no such wizard", async () => {
    renderAt("/wizards/nope");
    expect((await screen.findByText(/There is no wizard/)).textContent).toContain("nope");
  });

  it("starts from an app that is connected, picks what is in one, and says who sets up the others", async () => {
    who.admin = false;
    renderAt("/wizards/folder_digest");
    const drive = await screen.findByTestId("app-google_drive");
    expect(drive.textContent).toContain("Google Drive is not switched on");
    expect(drive.textContent).toContain("Ana Admin");
    expect(drive.querySelector("a")).toBeNull(); // a builder cannot open the admins' page
    expect((screen.getByLabelText("A Teams channel") as HTMLInputElement).checked).toBe(true); // Slack is the default, Teams works
    expect(screen.queryByTestId("question-slack_channel")).toBeNull();
    expect((screen.getByRole("button", { name: "Set it up" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /a folder/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Board papers" }));
    expect(screen.getByTestId("chosen-folder").textContent).toBe("Board papers");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Set it up" })); });
    const [, init] = apiFetch.mock.calls.find(([p]) => String(p).endsWith("/apply"))!;
    expect(init.json.answers).toEqual({ folder: { folder_id: "F1", label: "Board papers" }, where: "teams" });
    const waiting = await screen.findByTestId("wizard-waiting");
    expect(waiting.textContent).toContain("Google Drive is not switched on");
    expect(waiting.textContent).toContain("Ana Admin");
  });

  it("takes a pasted address, and leads an admin to the settings", async () => {
    renderAt("/wizards/folder_digest");
    const typed = (await screen.findByLabelText(/type its folder ID/)) as HTMLInputElement;
    fireEvent.change(typed, { target: { value: "https://drive.google.com/drive/folders/F9?usp=sharing" } });
    expect(typed.value).toBe("F9");
    expect((await screen.findByTestId("app-google_drive")).querySelector("a")?.getAttribute("href")).toBe("/settings/connectors");
  });

  it("keeps the cards of a wizard apart", async () => {
    const fs = await import("node:fs" as string); // vitest empties an imported stylesheet
    expect(fs.readFileSync("src/styles.css", "utf8")).toMatch(/\.wizards \.stack\.gap \{[^}]*flex-direction: column;[^}]*gap: \d+px/);
  });

  it("picks one of the project's tables for the numbers of a report", async () => {
    renderAt("/wizards/morning_report");
    const table = await screen.findByLabelText("Which table?");
    await screen.findByText("Sales (12 rows)");
    fireEvent.change(table, { target: { value: "Sales" } });
    await act(async () => { fireEvent.click(screen.getByTestId("wizard-create")); });
    const call = apiFetch.mock.calls.find(([p]) => String(p).endsWith("morning_report/apply"))!;
    expect(call[1].json).toEqual({ answers: { table: "Sales" } });
  });
});
