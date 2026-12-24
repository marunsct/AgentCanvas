// @vitest-environment jsdom
/** The pseudo-locale (HELP-12): the migrated pages shown with every catalogue message accented inside ⟦ ⟧. Whatever
 * plain English is left after taking out the messages and the fixture's own data skipped the catalogue: a string
 * still written in the code. The lint script finds such text in JSX; this finds it in code paths too (error
 * messages, labels kept in tables, defaults). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AppCard, AppInfo, AppRunOut, RunSummaryOut } from "../api/generated";
import { setLocale } from "./index";

const ATTRS = ["title", "aria-label", "placeholder", "alt"];

/** Words outside any message, once `data` (the fixture's own text) is taken out. */
function leftovers(root: HTMLElement, data: string[]): string[] {
  const texts = [root.textContent ?? "", ...[...root.querySelectorAll("*")].flatMap((el) =>
    ATTRS.map((a) => el.getAttribute(a)).filter((v): v is string => Boolean(v)))];
  return texts.flatMap((raw) => {
    let s = raw;
    for (const d of [...data].sort((a, b) => b.length - a.length)) s = s.split(d).join(" ");
    for (let prev = ""; prev !== s;) { prev = s; s = s.replace(/⟦[^⟦⟧]*⟧/g, " "); }
    // dates and times follow the browser in the pseudo-locale (as in English): their AM/PM is not a message
    return (s.match(/[A-Za-z]{2,}/g) ?? []).filter((w) => w !== "AM" && w !== "PM");
  });
}

const apps: AppCard[] = [
  { id: "dep_1", title: "Greeter", description: "Says hello.", icon: "sparkles", category: "Team", mode: "form", environment: "prod" },
  { id: "dep_2", title: "Helper", description: "Answers.", icon: "", category: "", mode: "chat", environment: "staging" },
] as AppCard[];
const appInfo = {
  id: "dep_1", title: "Greeter", description: "Says hello.", icon: "sparkles", category: "", mode: "form", environment: "prod",
  submit_label: "", ai_notice: "⟦àî⟧", output_layout: [], chat: null,
  form: { fields: [{ name: "who", type: { type: "string" }, io: "inout", primary: true }], sample: {}, attachments: null },
} as unknown as AppInfo;
const runs: AppRunOut[] = [{ run_id: "run_1", thread_id: "th_1", title: "", status: "success", started_at: new Date().toISOString() }] as AppRunOut[];

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => (path === "/apps" ? apps : path.endsWith("/runs") ? runs : path.endsWith("/batches") ? { items: [] } : appInfo)),
  apiDownload: vi.fn(), authFetch: vi.fn(), failed: vi.fn(), API_BASE: "/api/v1",
}));
vi.mock("../app/AuthGate", () => ({ AuthGate: ({ children }: { children: unknown }) => children }));

const { Summary } = await import("../summary/RunSummaryPage");
const { ApprovalLinkPage } = await import("../inbox/ApprovalLinkPage");
const { AppsPage } = await import("../apps/AppsPage");
const { AppPage } = await import("../apps/AppPage");
const { ResultView } = await import("../apps/ResultView");

beforeEach(() => localStorage.setItem("agentcanvas.locale", "pseudo"));
afterEach(async () => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); await setLocale("en"); });

const json = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
const withQuery = (ui: React.ReactNode, at = "/") => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>
  </QueryClientProvider>
);

describe("the migrated pages in the pseudo-locale", () => {
  it("a run's summary page", async () => {
    await setLocale("pseudo");
    const page = {
      title: "Greeter", status: "error", started_at: "2026-12-24T10:00:00Z", ended_at: "2026-12-24T10:00:05Z",
      expires_at: "2027-01-23T10:00:00Z", hidden: 2, ai_notice: "", error: "", input: [{ field: "who", label: "Who", value: "Ada" }],
      result: [], steps: [{ step: 1, text: "greet ran" }], approvals: [{ step: "Check", kind: "approval", outcome: "approved", decided_by: "Ana", decided_at: "2026-12-24T10:00:03Z" }],
    } as unknown as RunSummaryOut;
    const { container } = render(<Summary s={page} />);
    expect(leftovers(container, ["Greeter", "Who", "Ada", "greet ran", "Check", "Ana"])).toEqual([]);
  });

  it("an approval link's page, its error and its sign-in", async () => {
    const pending = {
      interrupt_id: "int_1", action: "deny", kind: "tool_approval", status: "pending", workflow_name: "Triage",
      project_name: "Ops", step: "Reply", deciders: "lee", recipient: "lee", expires_at: "2026-11-17T10:00:00Z",
      decided_at: null, sign_in: false, why_sign_in: null, inbox_path: "/inbox?item=int_1", locale: "de",
    };
    vi.stubGlobal("fetch", vi.fn(() => json(200, pending)));
    location.hash = "#tok.sig";
    const { container } = render(<ApprovalLinkPage />);
    await screen.findByTestId("approve-page");
    await screen.findByRole("button");
    expect(document.documentElement.lang).toBe("en-XA"); // this browser's choice beat the organisation's German
    expect(leftovers(container, ["Triage", "Ops", "Reply", "lee"])).toEqual([]);
    cleanup();
    vi.stubGlobal("fetch", vi.fn(() => json(200, { ...pending, status: "expired" })));
    const gone = render(<ApprovalLinkPage />);
    await screen.findByTestId("approve-gone");
    expect(leftovers(gone.container, ["Triage", "Ops", "Reply", "lee"])).toEqual([]);
  });

  it("the Apps gallery, an app's page and a result", async () => {
    await setLocale("pseudo");
    const gallery = render(withQuery(<AppsPage />));
    await screen.findByTestId("app-card-dep_2");
    expect(leftovers(gallery.container, ["Greeter", "Helper", "Says hello.", "Answers.", "Team", "staging"])).toEqual([]);
    cleanup();
    const app = render(withQuery(<Routes><Route path="/apps/:id" element={<AppPage />} /></Routes>, "/apps/dep_1"));
    await screen.findByTestId("app-form");
    // the input form itself (run/InputForm.tsx) is not migrated yet: its field shows the field's name
    expect(leftovers(app.container, ["Greeter", "Says hello.", "who", "Who"])).toEqual([]);
    cleanup();
    const result = render(<ResultView items={[{ field: "t", label: "Rows", kind: "table", value: Array.from({ length: 201 }, (_, i) => ({ n: i })) } as never]} />);
    expect(leftovers(result.container, ["Rows"]).filter((w) => w !== "n")).toEqual([]);
  });
});
