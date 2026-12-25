// @vitest-environment jsdom
/** P7: the page a form's visitor comes back to. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { FormPage } from "./FormPage";
import { FormStatusPage } from "./FormStatusPage";

const base = { title: "Ask us", sent_at: "2026-12-20T10:00:00Z", until: "2027-01-19T10:00:00Z", answer: [], locale: "en" };
let now: Record<string, unknown>;
let status = 200;
const calls: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  calls.length = 0;
  status = 200;
  now = { ...base, state: "waiting" };
  history.replaceState(null, "", "/f/status#fs_mine");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(status === 200 ? now : { detail: "internal words" }), { status });
  }));
});
afterEach(async () => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); await setLocale("en"); });

it("asks with the token in the body, never in an address or with a sign-in, and says that it waits", async () => {
  render(<FormStatusPage />);
  expect((await screen.findByTestId("form-status")).textContent).toContain("Still in progress");
  expect(calls[0].url).toBe("/api/v1/form-status");
  expect(JSON.parse(String(calls[0].init?.body))).toEqual({ token: "fs_mine" });
  expect(calls[0].init?.credentials).toBe("omit");
  now = { ...base, state: "done", answer: [{ label: "Reply text", kind: "text", value: "Dear Ada, yes." }] };
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  expect((await screen.findByTestId("app-result")).textContent).toContain("Dear Ada, yes.");
  expect(screen.getByTestId("form-status").dataset.state).toBe("done");
  expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
});

it("asks again by itself while it waits, and stops once it is decided", async () => {
  vi.useFakeTimers();
  render(<FormStatusPage />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(calls).toHaveLength(1);
  now = { ...base, state: "declined" };
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  expect(screen.getByTestId("form-status").textContent).toContain("Not accepted");
  expect(calls).toHaveLength(2);
  await act(() => vi.advanceTimersByTimeAsync(120_000));
  expect(calls).toHaveLength(2);
});

it("says that a link no longer opens, in words of its own", async () => {
  status = 404;
  render(<FormStatusPage />);
  const said = await screen.findByRole("alert");
  expect(said.textContent).toContain("does not open any more");
  expect(said.textContent).not.toContain("internal words");
});

it("speaks the language the form's organisation chose", async () => {
  now = { ...base, state: "done", locale: "de" };
  render(<FormStatusPage />);
  expect((await screen.findByText("Erledigt"))).toBeTruthy();
  expect(screen.getByText(/20\. Dezember 2026/)).toBeTruthy();
});

it("is where the form leads once it is sent, when the form has such a page", async () => {
  history.replaceState(null, "", "/f/fm_tok123");
  const info = { title: "Ask us", description: "", submit_label: "Send it", fields: [{ name: "who", label: "Your name", type: { type: "string", title: "Your name" } }] };
  let sent: Record<string, unknown> = { message: "Thanks", status_token: "fs_new", status_until: "2027-01-19T10:00:00Z" };
  vi.stubGlobal("fetch", vi.fn(async (_: string, init?: RequestInit) =>
    new Response(JSON.stringify(init?.method === "POST" ? sent : info), { status: 200 })));
  const send = async () => {
    render(<FormPage />);
    fireEvent.change(await screen.findByLabelText(/Your name/), { target: { value: "Ada" } });
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    await screen.findByTestId("form-done");
  };
  await send();
  expect(screen.getByRole("link", { name: "See how it is going" }).getAttribute("href")).toBe("/f/status#fs_new");
  expect(screen.getByTestId("form-status-link").textContent).toContain(`${location.origin}/f/status#fs_new`);
  cleanup();
  sent = { message: "Thanks" };
  await send();
  expect(screen.queryByTestId("form-status-link")).toBeNull();
});
