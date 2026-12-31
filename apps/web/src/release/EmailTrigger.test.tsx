// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

let connections: unknown[] = [];
const calls: [string, unknown][] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string, init?: { json?: unknown }) => {
    calls.push([path, init?.json]);
    if (path.includes("action-connections")) return connections;
    if (path.endsWith("/sample")) return { received_at: null };
    return {};
  }),
}));

const { NewEmailTrigger, EmailRow, choiceOf, mappingFor, suggest } = await import("./EmailTrigger");
const { normalize } = await import("../ir/model");

afterEach(() => { cleanup(); calls.length = 0; });

const wf = normalize({
  id: "wf_mail", name: "Support", state: { channels: [
    { name: "question", type: { type: "string" }, io: "in" }, { name: "customer_email", type: { type: "string" }, io: "in" },
    { name: "answer", type: { type: "string" }, io: "out" },
  ] }, nodes: [], edges: [],
});
const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("e-mail triggers (HELP-4)", () => {
  it("guesses which part of an e-mail fills each field, and keeps what was picked as templates", () => {
    expect(["question", "customer_email", "subject_line", "attachments", "who", "zzz"].map(suggest))
      .toEqual(["text", "from", "subject", "attachments", "from_name", ""]);
    expect(mappingFor({ question: "text", other: "" })).toEqual({ question: "{{ body.text }}" });
    expect(mappingFor({ other: "" })).toBeNull();
    expect(choiceOf({ question: "{{ body.text }}", x: "Dear {{ body.from_name }}" })).toEqual({ question: "text" });
  });

  it("makes a mailbox trigger from pickers, with no JSON", async () => {
    connections = [{ id: "ac_box", kind: "imap", name: "Support inbox", config: { address: "help@example.com" } },
      { id: "ac_smtp", kind: "smtp", name: "Outgoing", config: {} }];
    const onCreate = vi.fn(async () => true);
    wrap(<NewEmailTrigger onCreate={onCreate} wf={wf} />);
    const box = (await screen.findByLabelText("mailbox")) as HTMLSelectElement;
    expect([...box.options].map((o) => o.textContent)).toEqual(["Support inbox (help@example.com)"]); // mailboxes only
    expect((screen.getByLabelText("fill question with") as HTMLSelectElement).value).toBe("text");
    fireEvent.change(screen.getByLabelText("fill customer_email with"), { target: { value: "from_name" } });
    fireEvent.change(screen.getByLabelText("only from these senders"), { target: { value: "example.com, boss@partner.org" } });
    fireEvent.click(screen.getByRole("button", { name: "+ E-mail trigger" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith({
      source: "imap", connection_id: "ac_box", folder: "INBOX", senders: ["example.com", "boss@partner.org"],
      input_mapping: { question: "{{ body.text }}", customer_email: "{{ body.from_name }}" },
    }, undefined));
  });

  it("says to add a mailbox first, and a mail service needs none", async () => {
    connections = [];
    const onCreate = vi.fn(async () => true);
    wrap(<NewEmailTrigger onCreate={onCreate} wf={wf} />);
    expect((await screen.findByText(/No mailbox yet/)).querySelector("a")?.getAttribute("href")).toBe("/settings/action-connections");
    expect((screen.getByRole("button", { name: "+ E-mail trigger" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("where the mail comes from"), { target: { value: "mailgun" } });
    fireEvent.change(screen.getByLabelText("Mailgun signing key"), { target: { value: "key-1" } });
    fireEvent.click(screen.getByRole("button", { name: "+ E-mail trigger" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ source: "mailgun" }), "key-1"));
  });

  it("shows the address to send mail to, with a Copy button", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    const t = { id: "tr_m", kind: "email", enabled: true, config: { source: "imap", folder: "Support", senders: ["example.com"] },
      address: "help@example.com", url: null, secret_set: false } as never;
    wrap(<EmailRow t={t} act={async (c) => { await c(); }} onShown={() => {}} wf={wf} />);
    expect(screen.getByTestId("email-address").textContent).toBe("help@example.com");
    expect(screen.getByTestId("email-row").textContent).toContain("Only mail from example.com.");
    fireEvent.click(screen.getByRole("button", { name: "copy the mailbox's address" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("help@example.com"));
    expect(await screen.findByText("Copied.")).toBeTruthy();
  });

  it("lists the e-mails that did not start a run, and why", () => {
    const t = { id: "tr_s", kind: "email", enabled: true, config: { source: "imap" }, address: "help@example.com", url: null, secret_set: false,
      skipped_mail: [
        { at: "2026-12-26T10:00:00Z", sender: "eve@example.org", subject: "Offer", why: "sender", detail: "x" },
        { at: "2026-12-26T09:00:00Z", sender: "bo@example.com", subject: "", why: "refused", detail: "the deployment is not published" },
        { at: "2026-12-26T08:00:00Z", sender: "", subject: "", why: "too_large", detail: "12 MB" },
      ] } as never;
    wrap(<EmailRow t={t} act={async (c) => { await c(); }} onShown={() => {}} wf={wf} />);
    const box = screen.getByTestId("email-skipped");
    expect(box.querySelector("summary")?.textContent).toBe("3 e-mails did not start a run (last seven days)");
    const rows = [...box.querySelectorAll("li")].map((l) => l.textContent);
    expect(rows[0]).toContain("eve@example.org · “Offer”: this trigger takes no mail from this sender");
    expect(rows[1]).toContain("bo@example.com · “(no subject)”: the run could not start: the deployment is not published");
    expect(rows[2]).toMatch(/: larger than may be read$/);
  });

  it("asks for Mailgun's key until it is pasted", async () => {
    const t = { id: "tr_g", kind: "email", enabled: true, config: { source: "mailgun", auth: "preset", preset: "mailgun" },
      url: "/v1/hooks/tr_g", secret_set: false } as never;
    wrap(<EmailRow t={t} act={async (c) => { await c(); }} onShown={() => {}} wf={wf} />);
    expect(screen.getByTestId("email-address").textContent).toBe(`${location.origin}/api/v1/hooks/tr_g`);
    fireEvent.change(screen.getByLabelText("Mailgun signing key"), { target: { value: "key-2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls).toContainEqual(["/triggers/tr_g", { secret: "key-2" }]));
  });
});
