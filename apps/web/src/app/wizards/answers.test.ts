import { describe, expect, it } from "vitest";
import type { QuestionOut as RecipeQuestion } from "../../api/generated";
import { asked, fullUrl, initial, missing, toBody } from "./answers";

const Q: RecipeQuestion[] = [
  { id: "source", kind: "choice", label: "Where do the e-mails come in?", options: [{ value: "imap", label: "A mailbox" }, { value: "mailgun", label: "Mailgun" }] },
  { id: "mailbox", kind: "connection", label: "Which mailbox?", when: { source: "imap" } },
  { id: "sign_off", kind: "text", label: "Sign off as", default: "The support team" },
  { id: "send_from", kind: "connection", label: "Send from", required: false },
  { id: "zone", kind: "timezone", label: "Time zone", default: "UTC" },
  { id: "alert_to", kind: "emails", label: "Who hears when it stops working?" },
];

describe("outcome wizard answers (HELP-8)", () => {
  it("starts from defaults, the first choice, the browser's zone and the person's own address", () => {
    const a = initial(Q, "me@example.com");
    expect(a).toMatchObject({ source: "imap", sign_off: "The support team", alert_to: "me@example.com", mailbox: "" });
    expect(a.zone).toBeTruthy();
  });

  it("asks a question only when its condition holds, and sends only what is asked and filled in", () => {
    const a = { ...initial(Q, "me@example.com"), mailbox: "acn_1" };
    expect(asked(Q[1], a)).toBe(true);
    expect(toBody(Q, a)).toMatchObject({ source: "imap", mailbox: "acn_1" });
    const b = { ...a, source: "mailgun" };
    expect(asked(Q[1], b)).toBe(false);
    expect(toBody(Q, b).mailbox).toBeUndefined(); // the mailbox is not asked for Mailgun
    expect(toBody(Q, b).send_from).toBeUndefined(); // optional and empty
  });

  it("names the first required question still empty", () => {
    const a = initial(Q, "");
    expect(missing(Q, a)?.id).toBe("mailbox");
    expect(missing(Q, { ...a, source: "mailgun" })?.id).toBe("alert_to");
    expect(missing(Q, { ...a, source: "mailgun", alert_to: "x@example.com" })).toBeNull();
  });

  it("makes full addresses of a form link and an API path", () => {
    expect(fullUrl("/f/abc", "https://ac.example.com", "/api/v1")).toBe("https://ac.example.com/f/abc");
    expect(fullUrl("/v1/hooks/tr_1/s", "https://ac.example.com", "/api/v1")).toBe("https://ac.example.com/api/v1/hooks/tr_1/s");
  });
});
