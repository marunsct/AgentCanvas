// @vitest-environment jsdom
/** API tokens and service accounts: what is sent, shown once, asked before, and offered to whom. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { ApiTokens } = await import("./ApiTokens");
const { githubSnippet, PRESETS, ruleProblem, ServiceAccounts } = await import("./ServiceAccounts");
const { DialogHost } = await import("../ui/dialog");
const { useMe } = await import("../api/session");

const PERMS = [["runs.start", "Start runs", "user"], ["workflows.edit", "Edit workflows", "builder"]].map(([key, label, level]) => ({ key, label, level, description: "" }));
const token = (over: object = {}) => ({ id: "tok_1", name: "CI", prefix: "act_ab", role: "builder", email: "ada@example.com", scopes: null,
  project_ids: null, environments: null, expires_at: null, last_used_at: null, revoked_at: null, ...over });
let reads: Record<string, unknown>;
let change: (path: string, init: Init) => unknown;
const as = (role: "admin" | "builder") => useMe.setState((s) => ({ me: { ...s.me, role } }));

beforeEach(() => {
  as("admin");
  reads = { "/org/permissions": PERMS, "/projects": [{ id: "p1", name: "Default" }], "/org/settings": { offered_environments: ["dev", "prod"], limits: { effective: {} } },
    "/me/tokens": [], "/org/tokens": [], "/org/service-accounts": [] };
  change = () => ({});
  apiFetch.mockImplementation(async (path, init) => (init?.method ? change(path, init) : path in reads ? reads[path] : []));
});
afterEach(() => { cleanup(); apiFetch.mockReset(); as("admin"); });

const show = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DialogHost />{ui}</QueryClientProvider>);
const press = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const sent = () => apiFetch.mock.calls.filter(([, i]) => i?.method).map(([p, i]) => [i!.method, p, i!.json]);
const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const tick = (label: string) => fireEvent.click(screen.getByLabelText(label));

describe("API tokens", () => {
  it("creates one with its limits, shows it once, and starts the next from nothing", async () => {
    change = () => ({ ...token(), token: "act_secret" });
    show(<ApiTokens />);
    await screen.findByText("No tokens yet.");
    fill("token name", "  CI  ");
    tick("new token: limit environments");
    tick("new token: dev");
    await press("Create token");
    expect(sent()).toEqual([["POST", "/me/tokens", { name: "CI", role: "admin", expires_in_days: 90, scopes: null, project_ids: null, environments: ["dev"] }]]);
    expect((await screen.findByTestId("new-token")).textContent).toBe("act_secret");
    expect((screen.getByLabelText("token name") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("new token: limit environments") as HTMLInputElement).checked).toBe(false);
    await press("Done");
    expect(screen.queryByTestId("new-token")).toBeNull();
  });

  it("lets go of a permission the lower role picked afterwards does not have", async () => {
    show(<ApiTokens />);
    fireEvent.click(screen.getByLabelText("new token: limit permissions"));
    fireEvent.click(await screen.findByLabelText("new token: Edit workflows"));
    tick("new token: Start runs");
    tick("new token: Operator API only (the service's operators)");
    fill("token role", "viewer");
    expect(screen.queryByLabelText("new token: Edit workflows")).toBeNull();
    fill("token name", "CI");
    await press("Create token");
    expect((sent()[0][2] as Init["json"])!.scopes).toEqual(["runs.start", "operator"]); // was refused, with no box to untick
  });

  it("offers no lifetime longer than the organisation allows, and says when it could not be made", async () => {
    reads["/org/settings"] = { offered_environments: [], limits: { effective: { max_token_days: 7 } } };
    change = () => { throw new Error("too many tokens"); };
    show(<ApiTokens />);
    await waitFor(() => expect((screen.getByLabelText("token expiry") as HTMLSelectElement).options).toHaveLength(1));
    fill("token name", "CI");
    await press("Create token");
    expect((sent()[0][2] as Init["json"])!.expires_in_days).toBe(7);
    expect((await screen.findByRole("alert")).textContent).toContain("too many tokens");
    expect((screen.getByLabelText("token name") as HTMLInputElement).value).toBe("CI"); // kept, to try again
  });

  it("asks before revoking, one's own and anyone's, and offers it only for a token that works", async () => {
    reads["/me/tokens"] = [token(), token({ id: "tok_2", name: "old", revoked_at: "2020-01-01T00:00:00Z" })];
    reads["/org/tokens"] = [token({ id: "tok/3", name: "leaked" })];
    show(<ApiTokens />);
    await screen.findByLabelText("revoke leaked");
    expect(screen.queryByLabelText("revoke old")).toBeNull();
    fireEvent.click(screen.getByLabelText("revoke CI"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent()).toEqual([]);
    fireEvent.click(screen.getByLabelText("revoke leaked"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(sent()).toEqual([["DELETE", "/org/tokens/tok%2F3", undefined]]));
  });

  it("does not ask for everyone's tokens without the admin role", async () => {
    as("builder");
    show(<ApiTokens />);
    await screen.findByText("No tokens yet.");
    expect(apiFetch.mock.calls.map(([p]) => p)).not.toContain("/org/tokens");
    expect([...(screen.getByLabelText("token role") as HTMLSelectElement).options].map((o) => o.value)).not.toContain("admin");
  });
});

describe("service accounts", () => {
  const rule = (subject: string) => ({ issuer: "https://ci.example.com", audience: "ac", subject, claims: {} });
  const account = (over: object = {}) => ({ id: "sa_1", name: "release", role: "builder", description: "", scopes: null, project_ids: null, environments: null,
    active_tokens: 1, disabled_at: null, federations: [rule("repo:a"), rule("repo:b")], ...over });

  it("does not bring back a trusted provider removed a moment ago", async () => {
    reads["/org/service-accounts"] = [account()];
    let answer: (v: unknown) => void = () => undefined;
    change = (_p, init) => {
      const saved = account({ federations: init.json!.federations });
      reads["/org/service-accounts"] = new Promise((r) => { answer = () => r([saved]); }); // the list takes a while
      return saved;
    };
    show(<ServiceAccounts />);
    await act(async () => { fireEvent.click(await screen.findByLabelText("remove repo:a")); });
    const b = screen.getByLabelText("remove repo:b") as HTMLButtonElement;
    fireEvent.click(b); // before the page has read the account again
    expect(sent()).toHaveLength(1);
    await act(async () => answer(null));
    await waitFor(() => expect(screen.queryByLabelText("remove repo:a")).toBeNull());
    await act(async () => { fireEvent.click(screen.getByLabelText("remove repo:b")); });
    expect((sent()[1][2] as Init["json"])!.federations).toEqual([]); // it was [repo:a]
  });

  it("asks before a service account's token is revoked", async () => {
    reads["/org/service-accounts"] = [account()];
    reads["/org/service-accounts/sa_1/tokens"] = [token({ id: "tok_9", name: "deploy" })];
    show(<ServiceAccounts />);
    fireEvent.click(await screen.findByLabelText("revoke deploy"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent()).toEqual([]);
    fireEvent.click(screen.getByLabelText("revoke deploy"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(sent()).toEqual([["DELETE", "/org/service-accounts/sa_1/tokens/tok_9", undefined]]));
  });

  it("trusts a provider only with a rule that names someone", async () => {
    reads["/org/service-accounts"] = [account({ federations: [] })];
    show(<ServiceAccounts />);
    fireEvent.click(await screen.findByRole("button", { name: "Trust Kubernetes" }));
    expect(screen.getByText(/must be an https address/)).toBeTruthy();
    fireEvent.submit(screen.getByRole("form", { name: "release: new trusted provider" }));
    expect(sent()).toEqual([]);
    fill("rule issuer", "https://k8s.example.com");
    fill("rule subject", " *");
    expect(screen.getByText(/start with a fixed part/)).toBeTruthy();
    fill("rule subject", "system:x");
    await press("Trust it");
    expect(sent()).toEqual([["PATCH", "/org/service-accounts/sa_1", { federations: [
      { issuer: "https://k8s.example.com", audience: location.origin, subject: "system:x", claims: {} }] }]]);
  });

  it("disables and deletes, asking before the second", async () => {
    reads["/org/service-accounts"] = [account()];
    show(<ServiceAccounts />);
    await screen.findByText("release");
    await press("Disable");
    expect(sent()).toEqual([["PATCH", "/org/service-accounts/sa_1", { disabled: true }]]);
    await waitFor(() => expect((screen.getByRole("button", { name: "Disable" }) as HTMLButtonElement).disabled).toBe(false));
    change = () => { throw new Error("it is used by a pipeline"); };
    await press("Delete");
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
    expect((await screen.findByRole("alert")).textContent).toBe("it is used by a pipeline");
  });

  it("shows a job how to trade its token, for this account and server", () => {
    const text = githubSnippet("sa_1", "https://ac.example.com/api", "ac");
    expect(text).toContain("https://ac.example.com/api/v1/auth/token-exchange");
    expect(text).toContain('{\\"service_account_id\\": \\"sa_1\\"');
    expect(ruleProblem({ ...PRESETS["GitHub Actions"], audience: "ac" })).toBeNull();
    expect(ruleProblem(PRESETS["GitHub Actions"])).toMatch(/audience/);
  });
});
