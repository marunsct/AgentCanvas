// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

interface Asked { field: string; values: Record<string, string>; search: string | null; folder: string | null; cursor: string | null; identity: string }
const asks: Asked[] = [];
let answer: (a: Asked) => Record<string, unknown> = () => ({});
let admin = false;
const SLACK = { id: "slack", title: "Slack", org: { enabled: true }, connection: { service: "active", you: null } as { service: string | null; you: string | null } };
let app = SLACK;
vi.mock("../api/session", () => ({ useCanOrg: () => admin }));
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init: { json: Asked }) => {
    if (path === "/connectors") return { enabled: true, ask: [], connectors: [app] };
    asks.push(init.json);
    expect(path).toMatch(/^\/connectors\/[a-z_]+\/options\/[a-z_]+$/);
    return { options: [], cursor: null, needs: [], account: "you", problem: null, ...answer(init.json) };
  }),
}));

const { fromAddress, OptionPicker } = await import("./OptionPicker");
const { withId } = await import("../inspector/ConnectorFields");

afterEach(() => { cleanup(); asks.length = 0; admin = false; app = SLACK; });

const option = (id: string, label: string, more = {}) => ({ id, label, detail: null, folder: false, pickable: true, sets: {}, ...more });
const show = async (props: Record<string, unknown> = {}) => {
  const onPick = vi.fn();
  render(
    <MemoryRouter><QueryClientProvider client={new QueryClient()}>
      <OptionPicker connector="slack" owner="post_message" field="channel" picking={{ title: "a channel" }} values={{}} onPick={onPick} {...props} />
    </QueryClientProvider></MemoryRouter>,
  );
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: /^Choose / })); });
  return onPick;
};
const click = async (name: string) => { const b = await screen.findByRole("button", { name }); await act(async () => { fireEvent.click(b); }); };

describe("choosing what is inside an app (FIX-10)", () => {
  it("lists names, shows more, searches, and fills in the id", async () => {
    answer = (a) => a.search ? { options: [option("C9", "support")] } : a.cursor ? { options: [option("C2", "sales")] } : { options: [option("C1", "general")], cursor: "sealed" };
    const onPick = await show({ identity: "auto" });
    await screen.findByRole("button", { name: "general" });
    await click("Show more");
    await screen.findByRole("button", { name: "sales" });
    expect(asks.map((a) => a.cursor)).toEqual([null, "sealed"]);
    expect(asks[0].identity).toBe("auto");
    expect(screen.getByText(/what your own account sees/)).toBeTruthy(); // the step will use the organisation's
    const search = screen.getByRole("searchbox");
    fireEvent.change(search, { target: { value: "supp" } });
    fireEvent.keyDown(search, { key: "Enter" });
    await click("support");
    expect(asks.at(-1)!.search).toBe("supp");
    expect(onPick.mock.calls[0][0]).toEqual({ channel: "C9" });
    expect(screen.queryByRole("searchbox")).toBeNull(); // chosen: the list closes
  });

  it("asks for what comes first, one at a time, and hands on what the action has a field for", async () => {
    answer = (a) => a.field === "team_id" ? { options: [option("T1", "Sales")] }
      : a.values.team_id ? { options: [option("19:x", "General")] } : { needs: [{ field: "team_id", title: "a team" }] };
    const onPick = await show({ field: "channel_id" });
    expect(await screen.findByText("First choose a team:")).toBeTruthy();
    await click("Sales");
    await click("General");
    expect(onPick.mock.calls[0][0]).toEqual({ team_id: "T1", channel_id: "19:x" });
  });

  it("opens folders and fills in what goes with a file", async () => {
    answer = (a) => a.folder === "F1" ? { options: [option("D1", "Budget.xlsx", { sets: { drive_id: "b!1" } })] }
      : { options: [option("F1", "Reports", { folder: true, pickable: false })] };
    const onPick = await show({ field: "item_id", picking: { title: "a file", folders: true } });
    await screen.findByText("Reports");
    expect(screen.queryByRole("button", { name: "Reports" })).toBeNull(); // a folder is no file: it only opens
    await click("Open Reports");
    await click("Budget.xlsx");
    expect(onPick.mock.calls[0][0]).toEqual({ item_id: "D1", drive_id: "b!1" });
  });

  it("says why there is no list and who can help, and that typing works", async () => {
    answer = () => ({ problem: { kind: "off", detail: "x" } });
    await show();
    const said = (await screen.findByTestId("picker-problem")).textContent!;
    expect(said).toContain("not switched on");
    expect(said).toContain("An admin of your organisation switches it on");
    expect(said).toContain("You can still type the id.");
    cleanup(); admin = true;
    await show();
    expect((await screen.findByRole("link", { name: "Open Settings › Connectors." })).getAttribute("href")).toBe("/settings/connectors");
  });

  it("before the app is connected, says at once that a link or an id can be pasted (P5)", async () => {
    const closed = (props: Record<string, unknown> = {}) => render(
      <MemoryRouter><QueryClientProvider client={new QueryClient()}>
        <OptionPicker connector="slack" owner="post_message" field="channel" picking={{ title: "a channel", address: "/archives/(C[0-9]+)" }}
          values={{}} onPick={vi.fn()} identity="auto" {...props} />
      </QueryClientProvider></MemoryRouter>,
    );
    app = { ...SLACK, connection: { service: null, you: null } };
    closed();
    expect((await screen.findByTestId("picker-paste")).textContent).toContain("Paste its link into the field for now, or type its ID");
    cleanup();
    closed({ picking: { title: "a channel" } }); // its links hold no id: only the id is offered
    expect((await screen.findByTestId("picker-paste")).textContent).toContain("Type its ID");
    cleanup();
    app = { ...SLACK, connection: { service: null, you: "active" } }; // the person's own account can list them
    closed();
    await act(async () => {});
    expect(screen.queryByTestId("picker-paste")).toBeNull();
    cleanup();
    closed({ identity: "service" }); // but not where only the organisation's is used
    expect(await screen.findByTestId("picker-paste")).toBeTruthy();
  });

  it("shows no button where the id comes from an earlier step", () => {
    render(<QueryClientProvider client={new QueryClient()}>
      <OptionPicker connector="slack" owner="post_message" field="thread_ts" picking={{ typed: "From an earlier step" }} values={{}} onPick={vi.fn()} />
    </QueryClientProvider>);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("takes the id out of a pasted web address, and adds ids to a list field", () => {
    const p = { title: "a channel", address: "/archives/([A-Z0-9]{3,})" };
    expect(fromAddress("https://acme.slack.com/archives/C0123?x=1", p)).toBe("C0123");
    expect(fromAddress("https://acme.slack.com/", p)).toBe("https://acme.slack.com/");
    expect(fromAddress("{{ state.channel }}", p)).toBe("{{ state.channel }}");
    expect(fromAddress("https://teams.microsoft.com/l/channel/19%3Aabc%40thread.tacv2/General", { title: "x", address: "/channel/(19(?::|%3A)[^/?]+)" })).toBe("19:abc@thread.tacv2");
    expect(withId("", "a", false)).toBe('["a"]');
    expect(withId('["a"]', "a", false)).toBe('["a"]');
    expect(withId('[{"id":"a"}]', "b", true)).toBe('[{"id":"a"},{"id":"b"}]');
  });
});
