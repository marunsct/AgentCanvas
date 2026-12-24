// @vitest-environment jsdom
/** N5: a person turns on their own notice without an admin, in Settings and from the Inbox, and hears of new items. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { InboxItem } from "../api/queries";
import { useNewItems } from "../inbox/useNewItems";
import { DialogHost } from "../ui/dialog";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { NoticeOffer, YourNotices } = await import("./YourNotices");

const base = { mail: true, organisation: [] as string[], mine: false, address: "lee@example.com", may_set_organisation: false };
let answer = base;
beforeEach(() => { answer = base; apiFetch.mockImplementation(async (path: string) => (path === "/inbox/notices" ? answer : {})); });
afterEach(() => { cleanup(); apiFetch.mockReset(); });

const show = (ui: React.ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const ASKED = ["/me/preferences", { method: "PUT", json: { approval_email: true } }] as const;

describe("Settings › You › My notices", () => {
  it("turns the person's own e-mail on, and says what the organisation does", async () => {
    show(<YourNotices />);
    const box = await screen.findByRole<HTMLInputElement>("checkbox");
    expect(box.checked).toBe(false);
    expect(screen.getByTestId("your-notices-org").textContent).toContain("sends no notices of its own");
    expect(screen.queryByRole("link")).toBeNull(); // the organisation's settings are an admin's
    await act(async () => { fireEvent.click(box); });
    expect(apiFetch).toHaveBeenCalledWith(...ASKED);
    await waitFor(() => expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(true));
  });

  it("says why it cannot, without a mail server", async () => {
    answer = { ...base, mail: false, organisation: ["teams"] };
    show(<YourNotices />);
    expect((await screen.findByRole<HTMLInputElement>("checkbox")).disabled).toBe(true);
    expect(screen.getByTestId("your-notices-why").textContent).toContain("cannot send e-mail");
    expect(screen.getByTestId("your-notices-org").textContent).toContain("Microsoft Teams");
  });
});

describe("the Inbox's offer", () => {
  it("asks for the e-mail in one click, then goes", async () => {
    show(<NoticeOffer />);
    const button = await screen.findByRole("button", { name: "E-mail me when something waits" });
    await act(async () => { fireEvent.click(button); });
    expect(apiFetch).toHaveBeenCalledWith(...ASKED);
    await waitFor(() => expect(screen.queryByTestId("notice-offer")).toBeNull());
  });

  it.each([{ organisation: ["email"] }, { mine: true }, { mail: false }])("is not made when %j", async (over) => {
    answer = { ...base, ...over };
    show(<NoticeOffer />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByTestId("notice-offer")).toBeNull();
  });
});

describe("a new item while the app is open", () => {
  const item = (id: string, over = {}) => ({ id, kind: "approval", may_decide: true, workflow_name: "Expenses", ...over }) as InboxItem;
  function Bar({ items }: { items?: InboxItem[] }) {
    useNewItems(items);
    const go = useNavigate();
    return <button type="button" onClick={() => void go("/inbox")}>go</button>;
  }
  const ui = (items?: InboxItem[]) => <MemoryRouter><Bar items={items} /><DialogHost /></MemoryRouter>;
  const said = () => screen.queryAllByText(/open the Inbox/).map((x) => x.textContent);

  it("is said once, for what this person may decide, and not on the Inbox itself", () => {
    const r = render(ui());
    r.rerender(ui([item("a")]));
    expect(said()).toEqual([]); // it waited already
    r.rerender(ui([item("a"), item("b"), item("c", { may_decide: false }), item("d", { kind: "timer" })]));
    r.rerender(ui([item("a"), item("b")]));
    expect(said()).toEqual(["Expenses waits for your decision: open the Inbox"]);
    fireEvent.click(screen.getByRole("button", { name: "go" }));
    r.rerender(ui([item("a"), item("b"), item("e")]));
    expect(said()).toHaveLength(1);
  });
});
