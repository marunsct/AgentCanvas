// @vitest-environment jsdom
/** Deciding several waiting items at once (N7): only one step's approvals together, read before they are decided, and
 * each one's outcome shown. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { InboxItem } from "../api/queries";

const item = (id: string, over: Partial<InboxItem> = {}) => ({
  id, kind: "approval", payload: { value: `**Who:** ${id}\nA monitor` }, workflow_id: "wf_1", workflow_name: "Requests", node_label: "Check",
  canvas_node_id: "n_ok", thread_id: `th_${id}`, run_id: "r", created_at: new Date().toISOString(), status: "pending", decision: null, decided_at: null, may_decide: true, ...over,
});
let listed: unknown[] = [];
let answer: unknown = null;
const apiFetch = vi.fn(async (path: string, _init?: { json?: unknown }) => {
  if (path === "/inbox/notices") return { mail: true, organisation: ["email"], mine: false, address: "", may_set_organisation: false };
  if (path.startsWith("/inbox?status") || path.startsWith("/release-requests")) return [];
  if (path.startsWith("/inbox")) return listed;
  return answer;
});
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { InboxPage } = await import("./InboxPage");
const { DialogHost } = await import("../ui/dialog");
const { groupOf, inOneLine } = await import("./Together");

const show = (url = "/inbox") => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[url]}><InboxPage /><DialogHost /></MemoryRouter></QueryClientProvider>);
};
const boxes = async () => (await screen.findAllByRole("checkbox")) as HTMLInputElement[];
const sent = () => apiFetch.mock.calls.filter(([p]) => p.endsWith("/inbox/decisions"));

beforeEach(() => { apiFetch.mockClear(); });
afterEach(cleanup);

describe("deciding several at once", () => {
  it("chooses all like one, says what will happen, and shows each refusal on its own item", async () => {
    listed = [item("a"), item("b", { batch_row: 3, batch_name: "people.csv" }), item("c"), item("other", { canvas_node_id: "n_2", node_label: "Pay" }), item("other2", { canvas_node_id: "n_2", node_label: "Pay" })];
    answer = { decided: 2, failed: 1, results: [{ id: "a", ok: true, run_id: "r1" }, { id: "b", ok: false, error: "this step may not be decided by the person who started the run" }, { id: "c", ok: true, run_id: "r2" }] };
    show();
    const all = await boxes();
    expect(all).toHaveLength(5);
    expect(all[0].getAttribute("aria-label")).toBe("Choose: Who: a A monitor");
    fireEvent.click(all[0]);
    expect((await boxes()).map((b) => b.disabled)).toEqual([false, false, false, true, true]); // another step's
    const bar = screen.getByTestId("inbox-together");
    fireEvent.click(within(bar).getByRole("button", { name: "Choose all 3 like this" }));
    fireEvent.click(within(bar).getByRole("button", { name: "Approve 3" }));
    const dialog = await screen.findByTestId("dialog");
    expect(dialog.textContent).toContain("3 runs of Requests will go on past “Check”, each with what it asks now.");
    expect(within(dialog).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Who: a A monitor", "Row 3 of people.csv Who: b A monitor", "Who: c A monitor"]);
    expect(sent()).toHaveLength(0); // nothing before the answer
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve 3" }));
    const result = await screen.findByTestId("together-result");
    expect(sent()).toEqual([["/workflows/wf_1/inbox/decisions", { method: "POST", json: { interrupt_ids: ["a", "b", "c"], decision: "approve" } }]]);
    expect(result.textContent).toContain("2 items approved. 1 was not decided:");
    expect(result.textContent).toContain("Row 3 of people.csv Who: b A monitor — this step may not be decided by");
    const left = screen.getAllByTestId("inbox-item");
    expect(left.map((x) => x.id)).toEqual(["inbox-b", "inbox-other", "inbox-other2"]);
    expect(within(left[0]).getByRole("alert").textContent).toContain("who started the run");
    expect(screen.queryByTestId("inbox-together")).toBeNull();
  });

  it("does nothing when the person thinks again, and keeps the choice when the server cannot answer", async () => {
    listed = [item("a"), item("b")];
    show();
    for (const b of await boxes()) fireEvent.click(b);
    fireEvent.click(screen.getByRole("button", { name: "Reject 2" }));
    fireEvent.click(within(await screen.findByTestId("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByTestId("dialog")).toBeNull());
    expect(sent()).toHaveLength(0);
    apiFetch.mockImplementationOnce(async () => { throw new Error("no connection"); });
    fireEvent.click(screen.getByRole("button", { name: "Reject 2" }));
    fireEvent.click(within(await screen.findByTestId("dialog")).getByRole("button", { name: "Reject 2" }));
    expect((await screen.findByText(/could not be decided: no connection/)).getAttribute("role")).toBe("alert");
    expect((await boxes()).every((b) => b.checked)).toBe(true);
  });

  it("offers no choice for a lone item, a question, or what this person may not decide", async () => {
    listed = [item("a"), item("q", { kind: "input" }), item("q2", { kind: "input" }), item("no", { may_decide: false })];
    show();
    await waitFor(() => expect(screen.getAllByTestId("inbox-item")).toHaveLength(4));
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  });

  it("shows only a bulk run's rows when its page links here", async () => {
    listed = [item("a", { batch_id: "bat_1", batch_row: 1, batch_name: "people.csv" })];
    show("/inbox?batch=bat_1");
    expect((await screen.findByTestId("inbox-batch")).textContent).toBe("1 row of people.csv waiting here. Show everything that waits");
    expect(apiFetch.mock.calls.map(([p]) => p)).toContain("/inbox?batch_id=bat_1&limit=500");
    expect(screen.getByTestId("inbox-row").textContent).toBe("Row 1 of people.csv");
  });
});

it("tells items apart in one line, whatever they ask", () => {
  expect(inOneLine(item("x", { payload: { value: { cost_eur: 180, who: "Sam", note: "", tags: ["a", "b"] } } }))).toBe("Cost eur: 180, Who: Sam, Tags: a, b");
  expect(inOneLine(item("x", { kind: "tool_approval", payload: { action_requests: [{ name: "refund", args: { amount: 5 } }] } }))).toBe("refund: Amount: 5");
  expect(inOneLine(item("x", { payload: { value: "y".repeat(200) } }))).toHaveLength(120);
  expect(groupOf(item("x", { workflow_id: null }))).toBeNull();
});
