// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { NodeManifest } from "../api/types";
import nodeTypes from "../../../../packages/ir-schema/node-types.json";
import { triage } from "../test/fixtures";

const slack = {
  id: "slack", title: "Slack", auth: "oauth2", org: { enabled: true, params: {}, has_client: true },
  connection: { you: "active", service: null },
  actions: [{ name: "list_channels", title: "List channels", effect: "read" }, { name: "post_message", title: "Post a message", effect: "write" }],
  action_details: [
    { name: "list_channels", title: "List channels", effect: "read", input_schema: { type: "object", properties: {} } },
    { name: "post_message", title: "Post a message", effect: "write", description: "Posts it.",
      picking: { channel: { title: "a channel", needs: [], sets: [], folders: false, address: "/archives/([A-Z0-9]{3,})" }, thread_ts: { typed: "From an earlier step" } }, input_schema: {
      type: "object", required: ["channel", "text"],
      properties: { thread_ts: { type: "string", title: "Thread" }, channel: { type: "string", title: "Channel" }, text: { type: "string", title: "Text" } },
    } },
  ],
};
vi.mock("../api/session", () => ({ can: () => true, useCanOrg: () => false, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string) => {
    if (path === "/connectors") return { enabled: true, connectors: [slack, { ...slack, id: "github", title: "GitHub", org: { enabled: false } }, { ...slack, id: "pets", title: "Petstore", custom: true }] };
    if (path === "/connectors/slack") return slack;
    if (path === "/connectors/slack/options/post_message") return { options: [{ id: "C2", label: "support" }], cursor: null, needs: [], account: "you", problem: null };
    if (path === "/connectors/slack/test") return { ok: true, detail: "signed in as alice" };
    return new Promise(() => undefined);
  }),
}));

const { useEditor } = await import("../editor/store");
const { ConfigForm } = await import("./ConfigForm");
const { BusinessAppPanel } = await import("./ConnectorFields");
const manifest = (type: string) => nodeTypes.find((t) => t.type === type) as unknown as NodeManifest;
const wrap = (ui: React.ReactNode) => (
  <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MemoryRouter>
);
const lastPatch = (dispatch: ReturnType<typeof vi.fn>) => dispatch.mock.calls.at(-1)![0][0].patch.config;

afterEach(cleanup);

describe("business app blocks in the Inspector (COMP-3)", () => {
  it("picks the app, the action and fills in its fields from lists", async () => {
    const dispatch = vi.fn();
    useEditor.setState({ wf: triage(), dispatch });
    const step = { id: "s", type: "connector.action", name: "post", config: { connector: "slack", action: "post_message", arguments: { channel: "C1" } } } as never;
    render(wrap(<ConfigForm element={step} manifest={manifest("connector.action")} isResource={false} />));
    expect(await screen.findByRole("option", { name: "GitHub (not switched on)" })).toBeTruthy();
    expect(await screen.findByRole("option", { name: "Post a message (changes something)" })).toBeTruthy();
    expect(screen.getByText("Posts it.")).toBeTruthy();
    const labels = [...document.querySelectorAll(".connector-args label")].map((l) => [...l.childNodes].slice(0, 2).map((n) => n.textContent).join(""));
    expect(labels).toEqual(["Channel *", "Text *", "Thread"]); // required fields first
    const text = screen.getByLabelText("Text *");
    await act(async () => { fireEvent.focus(text); });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "ticket" })); }); // insert a data field
    expect(lastPatch(dispatch)).toMatchObject({ arguments: { text: "{{ state.ticket }}" } });
    await act(async () => { fireEvent.change(screen.getByLabelText("Channel *"), { target: { value: "" } }); });
    expect(lastPatch(dispatch)).toMatchObject({ arguments: { channel: null } });
  });

  it("fills in a channel from the app's own list, or from its pasted address (FIX-10)", async () => {
    const dispatch = vi.fn();
    useEditor.setState({ wf: triage(), dispatch });
    const step = { id: "s", type: "connector.action", name: "post", config: { connector: "slack", action: "post_message", identity: "auto", arguments: { text: "hi" } } } as never;
    render(wrap(<ConfigForm element={step} manifest={manifest("connector.action")} isResource={false} />));
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Choose a channel…" })); });
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "support" })); });
    expect(lastPatch(dispatch)).toMatchObject({ arguments: { channel: "C2" } });
    await act(async () => { fireEvent.change(screen.getByLabelText("Channel *"), { target: { value: "https://acme.slack.com/archives/C777" } }); });
    expect(lastPatch(dispatch)).toMatchObject({ arguments: { channel: "C777" } });
    expect(screen.getByText("From an earlier step.")).toBeTruthy(); // the thread is typed, and it says why
  });

  it("lists the organisation's own connectors by name, and says when a block's connector is gone", async () => {
    useEditor.setState({ wf: triage(), dispatch: vi.fn() });
    const step = { id: "s", type: "connector.action", name: "add", config: { connector: "removed-one" } } as never;
    render(wrap(<ConfigForm element={step} manifest={manifest("connector.action")} isResource={false} />));
    expect(await screen.findByRole("option", { name: "Petstore (your organisation's own)" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "removed-one (not a connector of this server or your organisation)" })).toBeTruthy();
  });

  it("says which actions an agent gets only when they are ticked", async () => {
    useEditor.setState({ wf: triage(), dispatch: vi.fn() });
    const before = slack.action_details;
    slack.action_details = [...before, { ...before[0]!, name: "archive", title: "Archive a channel", effect: "write", opt_in: true } as never];
    const app = { id: "r", type: "connector.app", name: "slack", config: { connector: "slack" } } as never;
    render(wrap(<ConfigForm element={app} manifest={manifest("connector.app")} isResource />));
    expect(await screen.findByRole("checkbox", { name: /Archive a channel.*changes something.*only when ticked/ })).toBeTruthy();
    expect(screen.getByText(/may take every action, except those marked “only when ticked”/)).toBeTruthy();
    slack.action_details = before;
  });

  it("ticks the actions an agent may take; none ticked means all", async () => {
    const dispatch = vi.fn();
    useEditor.setState({ wf: triage(), dispatch });
    const app = { id: "r", type: "connector.app", name: "slack", config: { connector: "slack" } } as never;
    render(wrap(<ConfigForm element={app} manifest={manifest("connector.app")} isResource />));
    expect(await screen.findByText("None ticked: the agent may take every action.")).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole("checkbox", { name: /Post a message/ })); });
    expect(dispatch.mock.calls.at(-1)![0][0]).toMatchObject({ op: "UpdateResource", patch: { config: { actions: ["post_message"] } } });
  });

  it("shows the connection the block uses and tests it", async () => {
    render(wrap(<BusinessAppPanel element={{ id: "r", type: "connector.app", name: "slack", config: { connector: "slack" } } as never} />));
    expect((await screen.findByTestId("business-app-connection")).textContent).toContain("connected your account at Slack");
    fireEvent.click(screen.getByRole("button", { name: "Test the connection" }));
    expect((await screen.findByRole("status")).textContent).toBe("Works: signed in as alice");
  });

  it("shows both connections a block that chooses by itself uses, and who connects the organisation's", async () => {
    render(wrap(<BusinessAppPanel element={{ id: "r", type: "connector.action", name: "post", config: { connector: "slack", identity: "auto" } } as never} />));
    const panel = await screen.findByTestId("business-app-connection");
    expect(panel.textContent).toContain("On a schedule, a trigger or once published, this acts as the organisation.");
    expect(panel.textContent).toContain("connected your account at Slack");
    expect(screen.getByTestId("auto-service-state").textContent).toBe("not connected the organisation's account at Slack An admin of your organisation connects it.");
  });

  it("says a builder cannot connect the service account", async () => {
    render(wrap(<BusinessAppPanel element={{ id: "r", type: "connector.app", name: "slack", config: { connector: "slack", identity: "service" } } as never} />));
    expect((await screen.findByTestId("business-app-connection")).textContent).toContain("An admin connects the service account.");
    expect(screen.queryByRole("button", { name: /Connect/ })).toBeNull();
  });
});
